"""Additional host-only checks for problems with several legal outputs."""
from collections import Counter

UNORDERED = {260, 301, 349, 442, 784, 2150, 241, 187, 229, 2092}
SPECIAL = UNORDERED | {162, 210, 406, 767, 791, 905, 1125, 2900, 888, 373, 2032, 2215,
                       667, 870, 1042, 1054, 1238, 1405, 2732, 927, 808}


def valid(qid, got, args, expected):
    # OutputVerifier has already checked all element types.
    if qid in UNORDERED:
        return Counter(got) == Counter(expected)
    if qid == 162:
        a = args["nums"]
        return (0 <= got < len(a) and (not got or a[got] > a[got - 1])
                and (got == len(a) - 1 or a[got] > a[got + 1]))
    if qid == 210:
        n = args["numCourses"]
        if not got:
            return expected == []
        order = {x: i for i, x in enumerate(got)}
        return (len(got) == n and order.keys() == set(range(n))
                and all(order[b] < order[a] for a, b in args["prerequisites"]))
    if qid == 406:
        return (sorted(got) == sorted(args["people"])
                and all(sum(x >= h for x, _ in got[:i]) == k for i, (h, k) in enumerate(got)))
    if qid == 767:
        counts = Counter(args["s"])
        if not got:
            return max(counts.values()) > (len(args["s"]) + 1) // 2
        return counts == Counter(got) and all(x != y for x, y in zip(got, got[1:]))
    if qid == 791:
        rank = {c: i for i, c in enumerate(args["order"])}
        ordered = [rank[c] for c in got if c in rank]
        return Counter(got) == Counter(args["s"]) and ordered == sorted(ordered)
    if qid == 905:
        return (Counter(got) == Counter(args["nums"])
                and all(x % 2 <= y % 2 for x, y in zip(got, got[1:])))
    if qid == 1125:
        people = args["people"]
        return (len(got) == len(set(got)) == len(expected)
                and all(0 <= i < len(people) for i in got)
                and set(args["req_skills"]) <= {s for i in got for s in people[i]})
    if qid == 888:
        # candy swap: any pair (a, b) with a in Alice's boxes, b in Bob's boxes
        # that equalises both totals is accepted (statement: "return any").
        if not isinstance(got, list) or len(got) != 2:
            return False
        a, b = args["aliceSizes"], args["bobSizes"]
        x, y = got
        return (x in a and y in b
                and sum(a) - x + y == sum(b) - y + x)
    if qid == 373:
        # k smallest pairs: equal sums allow several orders and several
        # selections.  Accept any k pairs whose sum multiset is the k smallest
        # and whose multiplicities fit nums1 x nums2.
        import heapq
        a, b = args["nums1"], args["nums2"]
        k = args["k"]
        if not isinstance(got, list) or len(got) != k:
            return False
        heap = [(a[i] + b[0], i, 0) for i in range(min(len(a), k))]
        heapq.heapify(heap)
        wanted = []
        while len(wanted) < k and heap:
            s, i, j = heapq.heappop(heap)
            wanted.append(s)
            if j + 1 < len(b):
                heapq.heappush(heap, (a[i] + b[j + 1], i, j + 1))
        if len(wanted) < k:
            return False
        sums = []
        used = Counter()
        for pair in got:
            if not isinstance(pair, list) or len(pair) != 2:
                return False
            u, v = pair
            sums.append(u + v)
            used[(u, v)] += 1
        ca, cb = Counter(a), Counter(b)
        if any(n > ca[u] * cb[v] for (u, v), n in used.items()
               if u in ca and v in cb):
            return False
        if any(u not in ca or v not in cb for u, v in used):
            return False
        return sorted(sums) == wanted
    if qid == 2032:
        # "can be in any order": distinct values present in at least two arrays.
        return (isinstance(got, list) and len(got) == len(set(got))
                and sorted(got) == sorted(expected))
    if qid == 2215:
        # both inner lists may be in any order; duplicates are not allowed.
        if not isinstance(got, list) or len(got) != 2:
            return False
        a, b = got
        return (isinstance(a, list) and isinstance(b, list)
                and len(a) == len(set(a)) and len(b) == len(set(b))
                and sorted(a) == sorted(expected[0])
                and sorted(b) == sorted(expected[1]))
    if qid == 667:
        n, k = args["n"], args["k"]
        if len(got) != n or sorted(got) != list(range(1, n + 1)):
            return False
        return len({abs(got[i + 1] - got[i]) for i in range(n - 1)}) == k
    if qid == 870:
        if sorted(got) != sorted(args["nums1"]):
            return False
        a, b = sorted(args["nums1"]), sorted(args["nums2"])
        best = 0
        for x in a:
            if best < len(b) and x > b[best]:
                best += 1
        return sum(x > y for x, y in zip(got, args["nums2"])) == best
    if qid == 1042:
        if len(got) != args["n"] or any(not isinstance(c, int) or not 1 <= c <= 4 for c in got):
            return False
        return all(got[x - 1] != got[y - 1] for x, y in args["paths"])
    if qid == 1054:
        return (sorted(got) == sorted(args["barcodes"])
                and all(x != y for x, y in zip(got, got[1:])))
    if qid == 1238:
        n, start = args["n"], args["start"]
        m = 1 << n
        if len(got) != m or got[0] != start or sorted(got) != list(range(m)):
            return False
        for i in range(m):
            d = got[i] ^ got[(i + 1) % m]
            if d == 0 or d & (d - 1):
                return False
        return True
    if qid == 1405:
        if not isinstance(got, str) or any(c not in "abc" for c in got):
            return False
        if (got.count("a") > args["a"] or got.count("b") > args["b"]
                or got.count("c") > args["c"]):
            return False
        if "aaa" in got or "bbb" in got or "ccc" in got:
            return False
        return len(got) == len(expected)
    if qid == 2732:
        if expected == []:
            return got == []
        g = args["grid"]
        if (not got or got != sorted(got) or len(set(got)) != len(got)
                or any(not 0 <= i < len(g) for i in got)):
            return False
        return all(sum(g[i][j] for i in got) <= len(got) // 2
                   for j in range(len(g[0])))
    if qid == 927:
        if expected == [-1, -1]:
            return got == [-1, -1]
        if not isinstance(got, list) or len(got) != 2:
            return False
        i, j = got
        arr = args["arr"]
        n = len(arr)
        if not (0 <= i < j < n) or not (i + 1 < j):
            return False
        def norm(seg):
            return "".join(str(x) for x in seg).lstrip("0") or "0"
        return norm(arr[:i + 1]) == norm(arr[i + 1:j]) == norm(arr[j:])
    if qid == 808:
        # The statement accepts any answer within 1e-5 of the exact probability.
        try:
            return abs(float(got) - float(expected)) <= 1e-5
        except (TypeError, ValueError):
            return False
    if qid == 2900:
        words, groups = args["words"], args["groups"]
        optimal = 1 + sum(x != y for x, y in zip(groups, groups[1:]))
        if len(got) != optimal:
            return False
        j, last = 0, None
        for word, group in zip(words, groups):
            if word == got[j] and last != group:
                j, last = j + 1, group
                if j == optimal:
                    return True
        return False
    raise ValueError(qid)
