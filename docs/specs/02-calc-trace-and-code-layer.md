# 02 – Calc Trace and Design Code Layer

> Build units: 1.1–1.5 · Depends on: 00

## 1. Goal
Build the two foundations that every engineering feature stands on:
1. **Calc trace:** the `CalcStep` record that powers the calc panel, the PDF and the failure messages
2. **Design code layer:** a swappable `DesignCode` interface with BS 8110 and EC2 implementations of load and material factors

## 2. Design
```python
@dataclass(frozen=True)
class Check:
    limit: float
    comparator: Literal["<=", ">=", "<", ">", "=="]
    status: Literal["pass", "fail", "info"]

@dataclass(frozen=True)
class CalcStep:
    id: str            # "beam.B12.flexure.span1.K"
    group: str         # "flexure" | "shear" | "deflection" | "detailing" | ...
    title: str
    clause: str        # "BS 8110-1:1997 cl. 3.4.4.4"
    formula: str       # "K = M / (b d² fcu)"
    substituted: str   # "K = 185.0e6 / (300 × 540² × 30)"
    value: float | str
    unit: str
    check: Check | None

@dataclass(frozen=True)
class Suggestion:
    message: str       # "Increase h to 525 mm"
    field: str         # "h_mm"
    proposed_value: float | str

@dataclass(frozen=True)
class DesignResult:
    status: Literal["pass", "fail"]
    steps: list[CalcStep]
    suggestions: list[Suggestion]
    reinforcement: dict  # typed per element later
```
- `DesignCode` (abstract): `name`, `uls_combinations()`, `sls_combinations()`, `gamma_m(purpose, situation="persistent")`, plus check methods added per element in later specs.
  - `purpose` (enum `GammaMPurpose`): `CONCRETE_FLEXURE_AXIAL`, `CONCRETE_SHEAR`, `CONCRETE_BOND`, `STEEL`. `situation`: `persistent | accidental`.
  - Every code answers every purpose (EC2 returns γc for all concrete purposes). Decided 2026-11-10 in unit 1.3.
- Implementations: `codes/bs8110/` and `codes/ec2/`. A registry: `get_code("BS8110" | "EC2")`.
- Units helpers in `engine/units.py`. Internally everything is N, mm and MPa.

## 3. Implementation

### Step 1: Calc trace types (unit 1.1)
```
Create engine/calc_trace/ with Check, CalcStep, Suggestion, DesignResult as in
spec 02 §2, plus Pydantic API mirrors. Add a helper `trace.step(...)` builder that
formats `substituted` with consistent significant figures.
Expose GET /api/v1/dev/sample-trace returning a sample DesignResult (dev only).
Tests: serialisation round-trip; status = "fail" if any step check fails.
```

### Step 2: DesignCode interface (unit 1.2)
```
Create engine/codes/base.py with abstract DesignCode (spec 02 §2) and a registry.
Create a FakeCode in tests that implements it. Write contract tests that any
DesignCode implementation must pass (parametrised so BS8110 and EC2 reuse them).
```

### Step 3: BS 8110 factors (unit 1.3)
```
Implement codes/bs8110/factors.py: partial safety factors for loads (ULS
combinations incl. dead+imposed and dead+imposed+wind per BS 8110-1 Table 2.1)
and materials (γm per Table 2.2). Every constant has a clause comment.
Mark anything uncertain with # VERIFY. Run the contract tests on BS8110.
```

### Step 4: EC2 factors (unit 1.4)
```
Implement codes/ec2/factors.py: EN 1990 ULS combinations (expression 6.10 as
default; 6.10a/6.10b selectable), ψ factors for imposed and wind loads, γc=1.5,
γs=1.15 (EN 1992-1-1 Table 2.1N), αcc as a parameter (default per UK NA = 0.85,
mark # VERIFY for Nigerian practice). Run the contract tests on EC2.
```

### Step 5: Units helpers (unit 1.5)
```
Create engine/units.py: kN↔N, kN·m↔N·mm, m↔mm, kPa↔N/mm², kN/m²↔N/mm².
Add tests. Add a test that scans engine/ for function parameters named with
mixed or missing units on known physical quantities and fails (simple regex rule).
```

## 4. Dependencies
- Specs: 00
- Libraries: pydantic (already present)

## 5. Scope limits
- No element design yet (beam starts in spec 04)
- No UI work beyond the dev endpoint
- Don't put any code-specific logic outside `codes/bs8110` and `codes/ec2`

## 6. Check when done
- [ ] CalcStep, DesignResult and Suggestion serialise through the API
- [ ] Contract tests pass for FakeCode, BS 8110 and EC2
- [ ] Every factor constant has a clause comment
- [ ] VERIFY items are listed in progress-tracker.md
- [ ] Units helper tests pass
- [ ] progress-tracker.md updated for units 1.1–1.5
