# Smart Home IoT Platform

Version 0.1.0 is a candidate for physical acceptance. Google Home Mini controls one Panasonic Wi-Fi air conditioner through Home Assistant Cloud and Panasonic Comfort Cloud. Both paths require Internet access. No MQTT broker or custom backend is required.

## Provision an isolated installation

1. Verify this model can switch on and off in the Panasonic app. On an ARM64 Orange Pi with Docker Compose v2, restrict port 8123 to the trusted LAN. Run `scripts/bootstrap.sh` from a persistent checkout. It creates runtime/config for a new installation. For existing HA instances, merge the packages include manually and back up the instance first.
2. Complete HA onboarding. Install HACS using https://www.hacs.xyz/docs/use/download/download/ and the community integration https://github.com/sockless-coding/panasonic_cc. Verify compatibility with HA 2026.3.4, authenticate locally and rename the selected entity to climate.voice_ac. Verify climate.turn_on and climate.turn_off in Developer Tools. Stop if unsupported.
3. Install Python dependencies with `python3 -m pip install -r requirements.txt` in a virtual environment. Run `python3 scripts/release.py`. Review the package and verify SHA256SUMS against an independently trusted build. For local commissioning, set HA_TOKEN through a private environment and run `python3 -m scripts.deploy dist/smart-home-iot-platform-v0.1.0.tar.gz "$APPROVED_SHA256"` with the approved digest. This restarts HA. Clear the token afterward.
4. Add switch.voice_ac_power to the dashboard. Enable Google Assistant in Home Assistant Cloud (subscription may be required). Disable automatic exposure, expose only this switch and assign the alias AC. Link Home Assistant Cloud in Google Home and sync devices. See https://www.home-assistant.io/integrations/google_assistant/.
5. Test “Hey Google, turn on the AC” and “Hey Google, turn off the AC”. Respect compressor restart delays. Compare HA and physical state each time. Voice acknowledgements and cached cloud state cannot prove physical execution.

## Delivery

Run Python tests with `python -m pytest`, then `scripts/check-ha.sh` on a Docker host. Only tag v0.1.0 after acceptance. Protect release tags. The release workflow publishes the verified package, metadata and checksum. The package excludes bootstrap files and credentials.

Use a private Jenkins job loaded from reviewed source only. Set RELEASE_REPOSITORY to the public owner/repository, TRUSTED_PROJECT_DIR to the persistent verified checkout on the orange-pi-private agent, and bind home-assistant-token via Jenkins Credentials. Provide Python with PyYAML and Compose access on the agent. Restrict approval to operators. Verify the digest independently before approving. Never run PR code on this host.

Deployment owns only packages/voice_ac_control.yaml. Keep this name reserved. Backups under runtime/backups contain the previous file or an absence marker. On failure inspect HA logs privately. If automatic recovery fails or deployment is interrupted, restore just that file or remove it for an absence marker, validate configuration and restart HA. Preserve .storage and secrets. For planned removal set enabled to false in a new reviewed build and unexpose the switch first.

## Acceptance record

Pending hardware checks AC-001 through AC-008 cover dashboard and voice in both directions, physical state, Internet loss, Panasonic outage and restart. Record timestamps, expected and observed state and recovery privately. Verify the real Jenkins approval, backup, failed deployment and recovery in staging before production. Never treat a stale or missing update as confirmation.
