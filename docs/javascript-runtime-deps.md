# JavaScript 运行时允许依赖的统一策略（2026-12-17）

背景：fullref 全量回归中 39 条 JavaScript Runtime Error，其中 38 条是缺少 LeetCode 风格 JS 运行时全局：
19 条 `_`（lodash）、7 条 `MinPriorityQueue`、7 条 `MaxPriorityQueue`、4 条 `PriorityQueue`（另有 888 也缺 `_`，计入 P0）。

## 策略

1. **允许** LeetCode JavaScript 环境的两类全局：lodash 的 `_`（只用到的纯函数子集）与
   `@datastructures-js/priority-queue` 风格的 `MinPriorityQueue` / `MaxPriorityQueue` / `PriorityQueue`。
   它们由 JS 驱动 prelude 提供（`harness/output_javascript.py` 的 `LODASH` / `PRIORITY_QUEUES`），
   在用户代码引用了对应符号且没有自行声明同名符号时注入。
2. **不允许**其它第三方模块：不能 `require`/`import` npm 包，不联网、不安装 npm；除上述两类外没有新增依赖。
3. 未引用这些符号的 JS 驱动逐字节不变（不改变既有语料行为）。

## 实现的 API

- `_`: `sum`, `max`, `min`, `countBy`, `isEqual`, `fill`, `reverse`（当前 1,260 题库 JS 参考解只用到这些）。
- `MinPriorityQueue` / `MaxPriorityQueue`：`new ...Queue()`, `new ...Queue({priority: fn})`, `enqueue(e[, p])`, `dequeue()`, `front()`, `size()`, `isEmpty()`, `toArray()`, `clear()`, 以及别名 `push`/`pop`/`top`。
  `dequeue()` / `front()` 返回 `{element, priority}`，并实现 `valueOf() => element`，因此两种 LeetCode 用法都成立：`.dequeue().element` 和 `sum -= queue.dequeue()`（q2163）或 `heap.front() >= i`（q3362）。
- `PriorityQueue(compareFn)` 或 `PriorityQueue({compare: fn})`：比较函数为负时 a 在前（标准 comparator 语义），`dequeue()` 直接返回元素；支持 `enqueue`/`dequeue`/`size`/`isEmpty`/`push`/`pop`。
- 等价 `Deque` 原有 prelude 保持不动。

## 验证

- `tests/test_js_dependency_shims.py`：注入条件、Node 下行为、PQ 的 .element/.priority 与 valueOf 两种取用方式。
- 37 条 P1-JS-deps + 888 javascript 重判：全部 Accepted（按 meta.n_cases 跑满例）。
- 不重判历史成绩；该改动改变 `judge_source_closure()`，旧结果是旧闭包身份。