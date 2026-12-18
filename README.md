# Smart Home IoT Platform

Run Home Assistant Container on an Orange Pi 5 Max and expose a single Panasonic Wi-Fi air conditioner to Google Home. Version 0.1.0 is a release candidate pending real device and Jenkins acceptance. Internet access is required.

## First installation

Use a trusted checkout on Ubuntu 22.04 ARM64 with Python 3.10+, python3-venv, Docker Engine, Compose v2 with --wait support, flock and Make. Use the same local account for future upgrades. Docker access grants administrative control. Restrict port 8123 to the trusted LAN. Check Docker storage before pulling the HA image.

```bash
./setup.sh --dry-run
./setup.sh
```

The preview checks the host without creating a virtual environment or changing runtime files. Setup creates a private virtual environment, initializes missing settings, installs verified components and starts HA. It refuses a conflicting Compose project or occupied port. For a pre-existing installation, back it up first. Merge the packages include from infrastructure/homeassistant/configuration.yaml manually if missing. The package filename voice_ac_control.yaml and switch.voice_ac_power are reserved for this project.

1. When prompted, open Home Assistant on port 8123 using the Pi's LAN address. Complete account creation and set the correct timezone.
2. Verify your AC in the Panasonic app. In HA, open **Settings → Devices & services → Add integration → Panasonic Comfort Cloud** and sign in. HACS authorization is optional for its own UI. The installer already manages the Panasonic component.
3. Create a long-lived access token under **Profile → Security**. Run the following command, enter the token at the hidden prompt and confirm the correct device by number. No entity rename is needed.

```bash
./setup.sh --resume
make doctor
```

The first onboarding pause exits with a nonzero status and instructions. Rerunning setup also resumes by checking the actual installation. The token is never written to the state file. The local mapping contains the registry ID and entity ID. Changed or unavailable devices block deployment. Use `make discover` to confirm a replacement, then `make deploy`.

4. Add Voice AC Power to the dashboard. In Home Assistant Cloud, enable Google Assistant and expose only that switch as AC. Link the service in Google Home. A subscription may be required. See [Google Assistant setup](https://www.home-assistant.io/integrations/google_assistant/).
5. Test dashboard control and “Hey Google, turn on the AC” and “Hey Google, turn off the AC”. Respect compressor restart delays. Check the physical device and HA together. A cached cloud state or a voice acknowledgement cannot prove physical execution. Setup never issues power commands.

## Operations

| Command | Purpose |
| --- | --- |
| make preflight | Check local dependencies, Docker ownership, resources, port and HTTPS connectivity |
| make setup | Start or resume initialization |
| make status | Display service state, installed files and the last checkpoint |
| make doctor | Verify authentication, device mapping and switch state |
| make start / stop / restart | Operate this checkout's container |
| make logs | View the last 100 container log lines privately |
| make discover | Select a Panasonic device interactively |
| make build / deploy | Build or deploy the current trusted checkout |
| make backup / rollback | Snapshot the managed package or restore the most recent different snapshot |
| make test / validate | Run Python tests or isolated HA and YAML validation |

Configure timezone, startup timeout, integration management and snapshot retention in infrastructure/provisioning.yaml. Existing infrastructure/.env values take precedence. Disable an integration installer to leave externally managed files untouched. Version and SHA-256 pins live in integrations/. Review upstream source and compatibility before replacing either pin. External version conflicts stop setup. Avoid updating the same component through HACS and provisioning.

State, entity selection and backups stay under runtime/. Keep these private. Package backups cover one managed file, not the HA database, accounts or unrelated configuration. A failed activation restores the previous package and checks recovery. If recovery fails, inspect logs privately and restore the corresponding runtime/backups snapshot or absence marker. Component updates have separate backups under runtime/backups/components. Inspect those manually after an interrupted component update. Do not edit .storage.

## Delivery

Run `.venv/bin/python -m pip install -r requirements-dev.txt` after setup for developer tools. Run `make test` and `make validate` on a Docker host. The CI workflow checks the generic package without household data. Release artifacts include the generic template and manifest. The installer compares release contents with a trusted local build before substituting the selected entity at runtime.

Use a private Jenkins job from reviewed source on the orange-pi-private agent. Set RELEASE_REPOSITORY to the public owner/repository and TRUSTED_PROJECT_DIR to the absolute path of the provisioned checkout for the approved release. Provide the home-assistant-token secret through Jenkins Credentials and verify APPROVED_SHA256 independently. The pipeline uses the same locked installer in non-interactive mode. A missing mapping or invalid token stops deployment. Restrict approval to operators and never run untrusted PR code on the Pi.

Complete hardware tests for restart, service outages, recovery and voice control. Test Jenkins approval and rollback in staging before production. See [CHANGELOGS.MD](CHANGELOGS.MD) for changes.
