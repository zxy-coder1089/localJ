# MciBench Demo Video · Narration (English)

---

## 0:00–0:15  Opening  [slide 1]

> This is MciBench, a problem-aligned resource and an interactive workbench for multilingual code intelligence. It supports code generation and directed translation across eight languages, and it attaches execution evidence to every candidate.

---

## 0:15–0:50  Problem  [slide 2]

> There are two blind spots in multilingual evaluation.
>
> First, when problems are only partially aligned, language effects and dataset composition are mixed together. You cannot tell whether a model is weak at Rust, or the Rust problems are simply harder.
>
> Second, pass@k collapses everything into a single number. It does not say how a model fails, and it does not say whether the candidates for the same problem agree with each other.
>
> MciBench starts from making these properties inspectable.

---

## 0:50–1:25  Resource  [slide 3]

> MciBench contains 1,489 algorithmic problems covering Python3, Java, C, C++, Rust, JavaScript, C# and Go.
>
> 332 of them have reference solutions in all eight languages, and execution validation extends all-language coverage to 1,466 problems.
>
> Translation is modelled as a directed task: A to B and B to A are counted separately, which gives 56 ordered language pairs.
>
> Every record keeps correctness, failure type, runtime and memory.

---

## 1:25–2:05  Behavioural uncertainty  [slide 4]

> For one problem, one model and one language, we take five candidates and re-execute them on eight shared probe inputs, comparing their behaviour rather than their source code.
>
> Returned values are normalised, exceptions are typed, and compile errors and timeouts are isolated into their own signatures, so they cannot create fake agreement.
>
> Pairwise agreement forms a kernel matrix; its normalised eigenvalues give a spectral entropy U between zero and one.
>
> In this example the candidates split into two blocks of three and two, with agreement 1.00 inside each block and 0.13 across them, so U equals 0.413.
>
> One caveat matters: U describes disagreement only. It is not a correctness signal, and no verdict enters the computation.



---

## 3:05–4:25  Live demo  [slide 7, then switch to the browser]

**Nothing is executed during the demo.** The run is a stored record: open it and read it. If the deployment is rebuilt and the record disappears, create the same run (q924 · JavaScript · glm-4-plus · 5 candidates · 8 probes, supplementary tests off) and substitute its numbers.

**Screen 1 — Benchmark overview.** Open http://119.29.239.29:9091/ , click **Benchmark** in the left sidebar.

> The system has two halves. This is the benchmark side, the visualisation over the released records. The header summarises the release: 1,489 generation problems and 100 translation problems, together with the submissions and models behind them.

**Screen 4 — back to the workbench.** Click **Generation and Quality** in the workbench sidebar.

> Now the other half. The benchmark tells you what models did on average; the workbench keeps every individual run, with its candidates and its evidence.

**Screen 5 — open the stored run.** In the list, find **Evaluation 10/21/2026, 3:29:11 PM** — q924, glm-4-plus, JavaScript, completed — and click **View**.

> This is a run I made earlier: q924, JavaScript, the glm-4-plus profile, five candidates, eight probe inputs. Everything here is a stored record, so nothing is re-executed for the video.

**Screen 6 — the four cards.** Point at the top row.

> Four numbers. Behavioural uncertainty is 0.102, the local pass rate is 80 percent, the mean pairwise agreement is 95 percent, and all five candidates were generated and evaluated.

**Screen 7 — the agreement matrix.** Point at the matrix.

> The matrix is the interesting part. Four candidates agree with each other on every probe, so their cells are all 1.00; candidate three disagrees on part of the probes, which is why its row and column read 0.88. The diagonal stays at 1 by construction.

**Screen 8 — the verdicts.** Scroll to the per-candidate table.

> The verdicts: candidates one, two, four and five are accepted with all 25 validation cases passing; candidate three is a wrong answer. So here the behavioural outlier is also the wrong candidate — which is what you would hope for, but it is not guaranteed.

**Screen 9 — the caveat.** Point at the disclaimer above the matrix.

> That is exactly why the page prints this line above the matrix: uncertainty is not correctness. A candidate can behave like the accepted ones and still be wrong, or behave differently and still pass. The matrix describes behaviour only; it never consumes a verdict.

---

## 4:25–4:40  Closing  [slide 8]

> The code is on GitHub at the MCIBench repository, and the demo address is on screen. Thank you.

## Recording notes

1. Record at 1920×1080, browser zoom 100 percent; fix the interface language before recording
2. Open the demo site and press Ctrl+F5 once, so no stale bundle is captured
3. Fixed demo path: Benchmark → Generation and Quality → search `Code-MUE` → `Code-MUE frozen pilot - test` → q1969
4. Keep the code segment to three files: `workbench/local/lab/metrics.py` (the entropy), `workbench/packages/server/internal/lab/service.go` (the proxy), `workbench/README.md` (data prerequisites)
5. Leave half a second of still frame between sections for subtitles
6. Check every number on screen against the narration: 1489 / 1466 / 56 / 92.1 / 77.0 / 59.2 / 85.8 / 58.4 / 0.413
