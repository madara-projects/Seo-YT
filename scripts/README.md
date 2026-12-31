# Utility scripts

Run these commands from the repository root.

- `python scripts/quote_quality_probe.py "Your quote" ["Another quote" ...]` sends each quote to the running local API and prints compact quality evidence.
- `python scripts/fidelity_judge_probe.py package.json [more.json ...]` runs the model review on each package in the files and prints its verdicts as JSON. The model review is the one Gemini request that checks final titles, a description and thumbnail lines against a script. Each file holds one object, or a list of objects, with `script`, `creator_brief`, `titles`, `description`, `thumbnail_texts` and `language`; the script's docstring shows the shape. An optional `expect_rejected` list adds one line per text saying whether the review agreed.
- `python scripts/fidelity_judge_probe.py --fixtures` runs the review on the adversarial packages of `docs/GATE_V3_PLAN.md` section 6 and reports each text it did not judge as expected.
- `python scripts/fidelity_judge_probe.py --show-prompt package.json` prints the exact prompt instead and sends nothing.
- `python scripts/fidelity_judge_probe.py --eval tests/fixtures/fidelity_eval_cases.json [--split dev|heldout|all] [--model MODEL] [--thinking-level LEVEL] [--only id,id] [--max-requests N] [--pause SECONDS] [--save results.json]` measures the review against the labelled set: one real Gemini request per script, then how many wrong texts it let through, how many honest ones it refused, accuracy per kind (title, description, thumbnail line, tag, hashtag), how much evidence was verified, and the mean time and tokens. The backup model is switched off for the run, and a spent daily quota or `--max-requests` ends it early. The "heldout" half was not used to tune the prompt; the numbers of 24 December 2026 are in `docs/CREATOR_QUALITY.md`.

A package file may also carry `tags` and `hashtags`; the review then names the ones the video is not about. The fixed tags `yt` and `shorts` and the hashtag `#shorts` are never judged.

With `quote_quality_probe.py`, each quote is a full `/analyze` request, so it spends YouTube and Gemini quota.

`fidelity_judge_probe.py` calls Gemini: every package object is one real Gemini request, so it spends calls of your quota (except with `--show-prompt`). It makes no YouTube request. Run it inside the app's environment (the container, or a shell that has the app's settings), because it uses the app's own Gemini configuration. It never prints a key or a setting.

For checks that must not spend quota, use the tests (`python -m pytest tests`), which never reach the network.

## Hosted machine

- `sh scripts/instabox/up.sh` starts or updates the app on an instabox.sh machine. Run it on that machine, inside the checkout. It checks the hosted settings in `.env` (the public host name, the OAuth redirect address, the admin token, cloud sync off) and stops with a plain sentence if one is wrong, and prints a note when the search-suggestion lookup is still on; then it gives the data folder on the persistent disk to the app's user, builds the image, starts the containers with `compose.yaml` and `compose.instabox.yaml`, and waits for `/health`. It never prints a value from `.env`. The whole setup is in `docs/DEPLOY_INSTABOX.md`.
