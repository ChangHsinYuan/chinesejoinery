"""大模型辅助拆解规划（可选外部服务，OpenAI 兼容 /chat/completions 接口）。

- 配置完全走参数 / 环境变量（不写死任何厂商列表）：
  LUBANLOCK_LLM_BASE_URL、LUBANLOCK_LLM_API_KEY、LUBANLOCK_LLM_MODEL，
  可选 LUBANLOCK_LLM_TIMEOUT、LUBANLOCK_LLM_TEMPERATURE；
  未设 LUBANLOCK_LLM_BASE_URL / API_KEY 时兜底读通用的 OPENAI_BASE_URL /
  OPENAI_API_KEY（任何 OpenAI 兼容网关都可以）。
- 流程：把杆骨架（盒子尺寸、每根杆的轴向与截面车道）写成提示词 → 让模型
  输出拆解计划 JSON（多件同向同时平移用 "pieces" 列表）→ 本地做与随机计划
  完全相同的弧一致性传播 + 连通剪枝校验；不合法就把原因回传给模型重试。
- 只用标准库 urllib，不发散请求；返回的计划格式与 sample_plan 一致：
  [(group_tuple, direction, steps_or_None), ...]。
"""
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .generator import (
    DIRECTIONS, _add, _apply_move_constraints, _connectable_ok, _norm_group,
)

ENV_BASE_URL = 'LUBANLOCK_LLM_BASE_URL'
ENV_API_KEY = 'LUBANLOCK_LLM_API_KEY'
ENV_MODEL = 'LUBANLOCK_LLM_MODEL'
ENV_TIMEOUT = 'LUBANLOCK_LLM_TIMEOUT'
ENV_TEMPERATURE = 'LUBANLOCK_LLM_TEMPERATURE'


class PlanError(ValueError):
    """模型给出的计划无法解析或不满足几何校验；消息会作为反馈回传给模型。"""


@dataclass
class LLMConfig:
    base_url: str
    model: str
    api_key: str = ''
    timeout: float = 60.0
    temperature: float = 0.2


def load_llm_config(base_url=None, api_key=None, model=None,
                    timeout=None, temperature=None):
    """按 显式参数 → LUBANLOCK_LLM_* 环境变量 → OPENAI_* 兜底 的顺序组装配置。"""
    base_url = (base_url or os.environ.get(ENV_BASE_URL)
                or os.environ.get('OPENAI_BASE_URL'))
    api_key = (api_key or os.environ.get(ENV_API_KEY)
               or os.environ.get('OPENAI_API_KEY', ''))
    model = model or os.environ.get(ENV_MODEL)
    if timeout is None:
        timeout = float(os.environ.get(ENV_TIMEOUT, '60'))
    if temperature is None:
        temperature = float(os.environ.get(ENV_TEMPERATURE, '0.2'))
    missing = []
    if not base_url:
        missing.append(ENV_BASE_URL)
    if not model:
        missing.append(ENV_MODEL)
    if missing:
        raise ValueError(
            'LLM planner needs base_url and model: pass llm_config= or set '
            + ', '.join(missing) + ' (optionally ' + ENV_API_KEY + ')'
        )
    return LLMConfig(
        base_url=str(base_url).rstrip('/'), model=str(model),
        api_key=str(api_key or ''), timeout=float(timeout),
        temperature=float(temperature),
    )


def chat_completion(config, messages, temperature=None):
    """POST {base_url}/chat/completions，返回 assistant 文本。"""
    url = config.base_url
    if not url.endswith('/chat/completions'):
        url = url + '/chat/completions'
    body = {
        'model': config.model,
        'messages': messages,
        'temperature': config.temperature if temperature is None else temperature,
        'stream': False,
    }
    headers = {'Content-Type': 'application/json'}
    if config.api_key:
        headers['Authorization'] = 'Bearer ' + config.api_key
    req = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        headers=headers, method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=config.timeout) as resp:
            raw = resp.read().decode('utf-8')
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode('utf-8', 'replace')[:500]
        finally:
            exc.close()
        raise RuntimeError(f'LLM API HTTP {exc.code}: {detail}') from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f'LLM API connection failed: {exc.reason}') from exc
    try:
        data = json.loads(raw)
        content = data['choices'][0]['message']['content']
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f'unexpected LLM API response: {raw[:500]}') from exc
    if isinstance(content, list):
        content = ''.join(
            part.get('text', '') for part in content if isinstance(part, dict)
        )
    return str(content)


def _rod_lines(skel):
    lines = []
    for i, (axis, la, lb) in enumerate(skel.slots):
        a_other = [a for a in range(3) if a != axis]
        u, w = a_other[0], a_other[1]
        lines.append(
            f'  {i}: 沿 {"xyz"[axis]} 轴，固定 {"xyz"[u]}∈{{{la},{la + 1}}}, '
            f'{"xyz"[w]}∈{{{lb},{lb + 1}}}'
        )
    return '\n'.join(lines)


def plan_messages(skel, *, feedback=None, multi=False, max_slide=2, max_group=3):
    """把骨架写成中文提示词；feedback 是上一次计划被拒的原因（可选）。"""
    dims = skel.dims
    if multi:
        group_rule = (
            f'可以多根杆在同一方向同时滑动：用 "pieces": [i, j, ...] 表示，'
            f'一次最多 {max_group} 根，组内各杆相对位置不变；每根杆只能被脱出一次。'
        )
    else:
        group_rule = '每一步只能移动一根杆："pieces" 列表只有一个元素。'
    system = (
        '你是鲁班锁（burr lock）拆解规划助手，只输出 JSON，不输出任何解释。\n'
        f'{dims[0]}×{dims[1]}×{dims[2]} 的盒子里有 {skel.n} 根 2×2×L 的直杆，'
        '每根杆沿 x/y/z 之一贯穿整个盒子。不同轴向的杆会在盒内重叠若干格，'
        '最终每个重叠格划归其中一根杆（相当于刻槽）；刻槽方案由生成器在你给出'
        '计划后搜索。所以你的计划只需满足：每一步移动的杆（组）沿指定方向滑动'
        '指定步数（或脱出盒外）的整段路径都不与「此时仍在场的其他杆」相撞，'
        '并且约束之间不矛盾（存在一种刻槽分配能让计划走通）。\n'
        '规则：\n'
        '1. 杆用编号 0..n-1 表示（见用户消息里的清单）。\n'
        '2. direction 取 "+x","-x","+y","-y","+z","-z" 之一。\n'
        f'3. steps 取整数 1..{max_slide}（有界滑动）或 "escape"（一直滑出盒子）。\n'
        '4. 每根杆只能脱出一次（"escape"）；最后最多剩 1 根杆未脱出（可省略）。\n'
        f'5. {group_rule}\n'
        '6. 杆沿自身轴向滑动最自然；横向滑动通常会被别的杆挡住，不建议。\n'
        '7. 计划要逐步可行：先脱出的杆必须真的能先出来。\n'
        '输出格式（只输出这个 JSON）：\n'
        '{"moves": [{"pieces": [3], "direction": "+z", "steps": "escape"}, '
        '{"pieces": [0], "direction": "-x", "steps": 1}]}'
    )
    user = (
        f'骨架：{dims[0]}×{dims[1]}×{dims[2]} 盒子，共 {skel.n} 根杆：\n'
        + _rod_lines(skel)
    )
    if feedback:
        user += (
            '\n\n上一次给出的计划被拒绝，原因：' + str(feedback)
            + '\n请修正后重新输出完整计划 JSON（只输出 JSON）。'
        )
    else:
        user += '\n\n请给出完整拆解计划 JSON。'
    return [
        {'role': 'system', 'content': system},
        {'role': 'user', 'content': user},
    ]


def _extract_json(text):
    """从模型回复里抠出 JSON：容忍 ```json 代码围栏和前后说明文字。"""
    cleaned = text.strip()
    fence = re.search(r'```(?:json)?\s*(.*?)```', cleaned, re.S)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    candidates = []
    for open_ch, close_ch in (('{', '}'), ('[', ']')):
        start = cleaned.find(open_ch)
        end = cleaned.rfind(close_ch)
        if start != -1 and end > start:
            candidates.append(cleaned[start:end + 1])
    for cand in candidates:
        try:
            return json.loads(cand)
        except ValueError:
            continue
    raise PlanError('回复不是合法 JSON（需要 {"moves": [...]}）')


def _norm_direction(raw):
    if not isinstance(raw, str):
        raise PlanError(f'direction 必须是字符串，收到 {raw!r}')
    s = raw.strip().lower().replace(' ', '')
    if len(s) == 2 and s[0] in '+-' and s[1] in 'xyz':
        return s
    if len(s) == 2 and s[0] in 'xyz' and s[1] in '+-':
        return s[1] + s[0]
    raise PlanError(
        f'非法方向 {raw!r}：只能是 +x,-x,+y,-y,+z,-z 之一（注意带正负号）'
    )


def _norm_steps(raw, max_slide):
    if raw is None:
        raise PlanError('缺少 steps：取 1..%d 的整数，或 "escape"' % max_slide)
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s in ('escape', 'out', 'none', 'null', 'inf', 'exit'):
            return None
        try:
            raw = int(s)
        except ValueError:
            raise PlanError(f'非法 steps {raw!r}：取 1..{max_slide} 的整数，或 "escape"')
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise PlanError(f'非法 steps {raw!r}：取 1..{max_slide} 的整数，或 "escape"')
    if not 1 <= raw <= max_slide:
        raise PlanError(f'steps={raw} 超出范围：有界滑动取 1..{max_slide}，脱出请用 "escape"')
    return raw


def parse_plan(text, n, *, multi=False, max_slide=2, max_group=3):
    """解析模型文本为内部 moves 格式；任何问题抛 PlanError（含可回传的原因）。"""
    data = _extract_json(text)
    if isinstance(data, dict):
        raw_moves = data.get('moves')
    else:
        raw_moves = data
    if not isinstance(raw_moves, list) or not raw_moves:
        raise PlanError('JSON 里缺少非空的 "moves" 列表')
    moves = []
    for k, item in enumerate(raw_moves, 1):
        if not isinstance(item, dict):
            raise PlanError(f'第 {k} 步不是对象：{item!r}')
        raw_pieces = item.get('pieces', item.get('piece', item.get('rods')))
        if isinstance(raw_pieces, int):
            raw_pieces = [raw_pieces]
        if not isinstance(raw_pieces, list) or not raw_pieces:
            raise PlanError(f'第 {k} 步缺少 "pieces" 列表（杆编号 0..{n - 1}）')
        pieces = []
        for p in raw_pieces:
            if isinstance(p, bool) or not isinstance(p, int):
                raise PlanError(f'第 {k} 步的杆编号 {p!r} 不是整数')
            if not 0 <= p < n:
                raise PlanError(f'第 {k} 步的杆编号 {p} 越界（应在 0..{n - 1}）')
            if p in pieces:
                raise PlanError(f'第 {k} 步重复列出杆 {p}')
            pieces.append(p)
        if len(pieces) > 1:
            if not multi:
                raise PlanError(
                    f'第 {k} 步同时移动了多根杆 {pieces}，但当前不允许同向多件平移'
                    '（multi=False），请每步只写一根杆'
                )
            if len(pieces) > max_group:
                raise PlanError(
                    f'第 {k} 步同时移动 {len(pieces)} 根杆，超过上限 {max_group}'
                )
        direction = _norm_direction(item.get('direction'))
        steps = _norm_steps(item.get('steps'), max_slide)
        moves.append((tuple(sorted(pieces)), direction, steps))
    return moves


def verify_plan(skel, moves, *, multi=False, max_slide=2, max_group=3):
    """本地校验计划：逐步弧一致性传播 + 连通剪枝；返回 (domain, 规范 moves)。"""
    domain = skel.initial_domain
    present = set(range(skel.n))
    removed = set()
    offsets = [(0, 0, 0)] * skel.n
    norm = []
    for k, mv in enumerate(moves, 1):
        if not (isinstance(mv, (tuple, list)) and len(mv) == 3):
            raise PlanError(f'第 {k} 步格式应为 (pieces, direction, steps)')
        raw, direction, steps = mv
        group = _norm_group(raw)
        if not group:
            raise PlanError(f'第 {k} 步没有杆')
        if len(set(group)) != len(group):
            raise PlanError(f'第 {k} 步重复列出杆 {group}')
        for i in group:
            if not 0 <= i < skel.n:
                raise PlanError(f'第 {k} 步杆编号 {i} 越界（应在 0..{skel.n - 1}）')
        if len(group) > 1:
            if not multi:
                raise PlanError(f'第 {k} 步同时移动多根杆 {group}，但 multi=False')
            if len(group) > max_group:
                raise PlanError(f'第 {k} 步同时移动 {len(group)} 根杆，超过上限 {max_group}')
        if direction not in DIRECTIONS:
            raise PlanError(f'第 {k} 步方向 {direction!r} 非法')
        if steps is not None:
            if isinstance(steps, bool) or not isinstance(steps, int):
                raise PlanError(f'第 {k} 步 steps={steps!r} 非法')
            if not 1 <= steps <= max_slide:
                raise PlanError(f'第 {k} 步 steps={steps} 超出 1..{max_slide}')
        gone = [i for i in group if i not in present]
        if gone:
            raise PlanError(
                f'第 {k} 步的杆 {gone} 已经脱出或不存在，不能再次移动'
            )
        what = '脱出' if steps is None else f'滑 {steps} 格'
        nd = _apply_move_constraints(domain, skel, group, direction, steps,
                                     offsets, present)
        if nd is None:
            raise PlanError(
                f'第 {k} 步：杆 {list(group)} 沿 {direction} {what} 与仍在场的其他杆'
                '约束矛盾（路径被必属别根的格挡住，或反过来会拆散别根）'
            )
        if not _connectable_ok(nd, skel):
            raise PlanError(
                f'第 {k} 步：杆 {list(group)} 沿 {direction} {what} 的约束会让某根杆'
                '的强制格断开（不可能连通）'
            )
        domain = nd
        if steps is None:
            for i in group:
                present.discard(i)
                removed.add(i)
        else:
            for i in group:
                offsets[i] = _add(offsets[i], DIRECTIONS[direction], steps)
        norm.append((group, direction, steps))
    if len(present) > 1:
        raise PlanError(
            f'计划结束时还有 {len(present)} 根杆未脱出（{sorted(present)}）：'
            '请给它们加上 "escape" 步骤，最终最多留 1 根杆'
        )
    return domain, norm


def plan_with_llm(config, skel, *, feedback=None, multi=False, max_slide=2,
                  max_group=3, temperature=None):
    """调用一次大模型 → 解析 → 本地校验；返回 (domain, moves, raw_text)。

    解析/校验失败抛 PlanError（消息可直接作为下一次的 feedback）。
    """
    messages = plan_messages(skel, feedback=feedback, multi=multi,
                             max_slide=max_slide, max_group=max_group)
    text = chat_completion(config, messages, temperature=temperature)
    moves = parse_plan(text, skel.n, multi=multi, max_slide=max_slide,
                       max_group=max_group)
    domain, norm = verify_plan(skel, moves, multi=multi, max_slide=max_slide,
                               max_group=max_group)
    return domain, norm, text
