"""Input-only JavaScript runtime helpers; no expected values or checkers."""
import re

SERIALIZER = r'''
function _mci_json(value) {
    if (typeof value === 'bigint') return value.toString();
    if (Array.isArray(value)) return '[' + value.map(_mci_json).join(',') + ']';
    if (value !== null && typeof value === 'object') {
        return '{' + Object.keys(value).map(k => JSON.stringify(k) + ':' + _mci_json(value[k])).join(',') + '}';
    }
    if (typeof value === 'number' && !Number.isFinite(value)) throw new Error('nonfinite output');
    const encoded = JSON.stringify(value);
    if (encoded === undefined) throw new Error('undefined output');
    return encoded;
}
'''

DEQUE = r'''
class Deque {
    constructor(values = []) { this.clear(); for (const value of values) this.pushBack(value); }
    pushBack(value) { this.data.set(this.end++, value); }
    pushFront(value) { this.data.set(--this.start, value); }
    popBack() { if (this.isEmpty()) return undefined; const i = --this.end; const value = this.data.get(i); this.data.delete(i); return value; }
    popFront() { if (this.isEmpty()) return undefined; const i = this.start++; const value = this.data.get(i); this.data.delete(i); return value; }
    front() { return this.data.get(this.start); }
    back() { return this.data.get(this.end - 1); }
    size() { return this.end - this.start; }
    isEmpty() { return this.start === this.end; }
    at(i) { return i >= 0 && i < this.size() ? this.data.get(this.start + i) : undefined; }
    clear() { this.data = new Map(); this.start = 0; this.end = 0; }
}
'''


LODASH = r'''
const _ = (() => {
    const isEqual = (a, b) => {
        if (a === b) return true;
        if (typeof a === 'number' && typeof b === 'number' && Number.isNaN(a) && Number.isNaN(b)) return true;
        if (Array.isArray(a) || Array.isArray(b)) {
            if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
            for (let i = 0; i < a.length; i++) if (!isEqual(a[i], b[i])) return false;
            return true;
        }
        if (a && b && typeof a === 'object' && typeof b === 'object') {
            const ka = Object.keys(a), kb = Object.keys(b);
            if (ka.length !== kb.length) return false;
            for (const k of ka) if (!Object.prototype.hasOwnProperty.call(b, k) || !isEqual(a[k], b[k])) return false;
            return true;
        }
        return false;
    };
    const sum = arr => { let s = 0; for (const x of arr) s += x; return s; };
    const max = arr => { let r; for (const x of arr) if (r === undefined || x > r) r = x; return r; };
    const min = arr => { let r; for (const x of arr) if (r === undefined || x < r) r = x; return r; };
    const countBy = (coll, iteratee) => {
        const out = {};
        for (const x of coll) {
            const k = typeof iteratee === 'function' ? iteratee(x) : (typeof iteratee === 'string' ? x[iteratee] : x);
            out[k] = (out[k] || 0) + 1;
        }
        return out;
    };
    const fill = (arr, value, start, end) => {
        let s = start === undefined ? 0 : start, e = end === undefined ? arr.length : end;
        if (s < 0) s = Math.max(arr.length + s, 0);
        if (e < 0) e = Math.max(arr.length + e, 0);
        for (let i = s; i < e && i < arr.length; i++) arr[i] = value;
        return arr;
    };
    const reverse = arr => arr.reverse();
    return {isEqual, sum, max, min, countBy, fill, reverse};
})();
'''

PRIORITY_QUEUES = r'''
class _MciPQResult {
    constructor(element, priority) { this.element = element; this.priority = priority; }
    valueOf() { return this.element; }
    toString() { return String(this.element); }
}
class _MciBasePQ {
    constructor(isMax, options) {
        this._h = []; this._seq = 0; this._isMax = isMax;
        this._priorityFn = (options && typeof options.priority === 'function') ? options.priority : null;
    }
    _better(a, b) {
        if (a.priority !== b.priority) return this._isMax ? a.priority > b.priority : a.priority < b.priority;
        return a.seq < b.seq;
    }
    _swap(i, j) { const t = this._h[i]; this._h[i] = this._h[j]; this._h[j] = t; }
    _up(i) { while (i > 0) { const p = (i - 1) >> 1; if (!this._better(this._h[i], this._h[p])) break; this._swap(i, p); i = p; } }
    _down(i) {
        for (;;) {
            let best = i; const l = i * 2 + 1, r = l + 1;
            if (l < this._h.length && this._better(this._h[l], this._h[best])) best = l;
            if (r < this._h.length && this._better(this._h[r], this._h[best])) best = r;
            if (best === i) break;
            this._swap(i, best); i = best;
        }
    }
    enqueue(element, priority) {
        if (priority === undefined && !this._priorityFn) priority = element;
        if (this._priorityFn) priority = this._priorityFn(element);
        this._h.push({element, priority, seq: this._seq++});
        this._up(this._h.length - 1);
        return this;
    }
    dequeue() {
        if (!this._h.length) return null;
        const top = this._h[0], last = this._h.pop();
        if (this._h.length) { this._h[0] = last; this._down(0); }
        return new _MciPQResult(top.element, top.priority);
    }
    front() {
        if (!this._h.length) return null;
        return new _MciPQResult(this._h[0].element, this._h[0].priority);
    }
    size() { return this._h.length; }
    isEmpty() { return this._h.length === 0; }
    toArray() { return this._h.map(x => new _MciPQResult(x.element, x.priority)); }
    clear() { this._h = []; }
    push(element, priority) { return this.enqueue(element, priority); }
    pop() { return this.dequeue(); }
    top() { return this.front(); }
}
class MinPriorityQueue extends _MciBasePQ { constructor(options) { super(false, options); } }
class MaxPriorityQueue extends _MciBasePQ { constructor(options) { super(true, options); } }
class PriorityQueue {
    constructor(arg) {
        this._h = []; this._seq = 0;
        if (typeof arg === 'function') this._compare = arg;
        else if (arg && typeof arg.compare === 'function') this._compare = arg.compare;
        else this._compare = (a, b) => (a < b ? -1 : (a > b ? 1 : 0));
    }
    _better(a, b) { const c = this._compare(a.element, b.element); if (c !== 0) return c < 0; return a.seq < b.seq; }
    _swap(i, j) { const t = this._h[i]; this._h[i] = this._h[j]; this._h[j] = t; }
    _up(i) { while (i > 0) { const p = (i - 1) >> 1; if (!this._better(this._h[i], this._h[p])) break; this._swap(i, p); i = p; } }
    _down(i) {
        for (;;) {
            let best = i; const l = i * 2 + 1, r = l + 1;
            if (l < this._h.length && this._better(this._h[l], this._h[best])) best = l;
            if (r < this._h.length && this._better(this._h[r], this._h[best])) best = r;
            if (best === i) break;
            this._swap(i, best); i = best;
        }
    }
    enqueue(element) { this._h.push({element, seq: this._seq++}); this._up(this._h.length - 1); return this; }
    dequeue() {
        if (!this._h.length) return null;
        const top = this._h[0], last = this._h.pop();
        if (this._h.length) { this._h[0] = last; this._down(0); }
        return top.element;
    }
    front() { return this._h.length ? this._h[0].element : null; }
    size() { return this._h.length; }
    isEmpty() { return this._h.length === 0; }
    toArray() { return this._h.map(x => x.element); }
    clear() { this._h = []; }
    push(element) { return this.enqueue(element); }
    pop() { return this.dequeue(); }
    top() { return this.front(); }
}
'''


def helpers(user_code):
    owns_deque = re.search(r'\b(?:class|function|const|let|var)\s+Deque\b', user_code)
    parts = [SERIALIZER, '' if owns_deque else DEQUE]
    # LeetCode's JavaScript runtime exposes lodash as _ and the priority-queue
    # classes; provide deterministic local shims only when the user code uses them
    # and does not define its own symbol of the same name.
    if (re.search(r'(?<![\w$])_\.\w+', user_code)
            and not re.search(r'\b(?:class|function|const|let|var)\s+_\b', user_code)):
        parts.append(LODASH)
    if (re.search(r'\b(?:MinPriorityQueue|MaxPriorityQueue|PriorityQueue)\b', user_code)
            and not re.search(r'\b(?:class|function|const|let|var)\s+(?:MinPriorityQueue|MaxPriorityQueue|PriorityQueue)\b', user_code)):
        parts.append(PRIORITY_QUEUES)
    return ''.join(parts)
