"""Additional host-only checks for problems with several legal outputs."""
from collections import Counter

UNORDERED = {260, 301, 349, 442, 784, 2150}
SPECIAL = UNORDERED | {162, 210, 406, 767, 791, 905, 1125, 2900}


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
