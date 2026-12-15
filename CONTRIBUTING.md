# Contributing

Use a short-lived branch and open a pull request against main. Reproduce failures offline. Use test doubles for controllers and never run a live heating request from CI. Keep installation examples synthetic and review the generated ZIPs before publishing.

Run the unit tests and package checks described in the [README](README.md#development). To change the demo, edit `examples/generate.py`, regenerate all three files and check the result in offline simulation. Keep the dashboard available in English and German. Document the tested hardware, firmware and any limitations.

For maintainers, the Test and package workflow validates pull requests and main. After reviewing the installation tests, run the workflow manually on main with the stable version tag specified in plugin.cfg, for example `v1.4.0`. The publication job checks the main commit, stages the release as a draft, compares all uploaded files and verifies them again after publication. Review any existing draft before retrying.
