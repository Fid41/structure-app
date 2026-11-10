---
description: Review a finished spec against its checklist. Usage: /check-spec 01
---
Arguments: $ARGUMENTS
The first word of the arguments is the spec number.
Read the spec in docs/specs/ whose filename starts with the spec number.
Go through every box in "6. Check when done". For each one say:
- ✓ met: how you verified it (test name, command, file)
- ✗ not met: what is missing
- 👤 needs human check: what I should look at myself
Do not change any code. Update docs/progress-tracker.md with the result.
