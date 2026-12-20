# Contributing

Issues and pull requests are welcome, especially: local catalog adapters
(national networks report smaller aftershocks than ComCat), district
fragility presets, and translations of the re-occupancy sheet.

Rules that keep the project honest:
- Any model or threshold change must re-run `scripts/train.py` and update
  `docs/evaluation.json` and the README numbers in the same PR.
- No claim may exceed what the grouped/temporal evaluation shows; limits
  are printed, not hidden.
- Tests must pass offline: `python -m unittest discover -s tests`.
