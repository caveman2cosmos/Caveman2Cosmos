# Unit presence regression

Run with Python 3 on Windows, with the repository's VC7.1 dependencies installed:

```text
python Test/UnitPresenceRegression.py
```

`--dependency-root` selects a directory containing the compiler, Windows SDK and Boost dependencies.
`--output-directory` selects the generated source, native executable and log directory.
The default output is under `Build`, outside production sources. The runner locates shared
dependencies through Git's common directory when running from a worktree.

The fixture compiles actual methods extracted from the current checkout. It covers:

- Unit-type index rebuilding, including a unit that grants multiple presence buildings.
- Duplicate providers, the last provider leaving, cargo, death, ownership and civic gates.
- Early scan completion before 15,000 ordinary units once all provider types are found.
- Human city synchronization skips ordinary units, foreign providers, AI cities and unrelated
  stack-support invalidations, while retaining provider cargo and death updates.
- Native valuation delegation and its existing cache, production thresholds, property requests,
  training availability, training time and the existing random production gate.
- Staying in the current city, requiring a separate escort, deduplicating escort requests,
  returning with an escort and waiting when return fails.
- Zero-delta trade-route setters for cities and players, with nonzero positive controls.
- Integration checks for dispatch and XML Alpha limits/conditions.

This is a component regression, not a game simulation. Native building-value inputs,
building transitions, movement and contract dispatch have fixture adapters. The real
building valuation engine, full building processing, saved-game loading and combat require
separate integration validation. A full DLL build checks all production translation units.
