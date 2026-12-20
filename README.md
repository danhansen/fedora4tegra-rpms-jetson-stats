# jetson-stats for Fedora

Upstream: https://github.com/rbonghi/jetson_stats, release 7.3.0, commit
`57c6f30dea2e887e6b2002ebe33b8acf16d3530a`. The spec verifies the PyPI source
archive's SHA-256. License: AGPL-3.0-or-later.

Build from the umbrella project's integration directory:

```sh
make tools                  # once, if the Fedora RPM builder is not present
make jetson-stats-rpm
```

This uses ordinary Fedora Python RPM macros and Mock in the existing Fedora 45
Podman build environment. Both this RPM and its python3-smbus2 dependency are
noarch: building on x86 does not require QEMU. Build outputs and logs are under
`integration/work/python-rpms/{smbus2,jetson-stats}/{srpm,rpm}`. Make reuses an
unchanged package. Override `PYTHON_RPM_WORK`, `PYTHON_RPM_MEMORY` (default 2g),
`PYTHON_RPM_SWAP` (3g), `PYTHON_RPM_CONFIG` or the existing tool image/cache
variables if necessary. Standard `mock --buildsrpm` / `mock --rebuild` can also
build these specs; make the smbus2 RPM available as a build dependency first.

Install both noarch RPMs with DNF. Installation creates the `jtop` group but does
not add users or enable/start the daemon. Once hardware behavior is qualified,
activation is explicit:

```sh
sudo systemctl enable --now jtop.service
sudo jtop
```

An administrator can grant non-root access with `sudo usermod -aG jtop USER`
followed by a fresh login. This is a powerful hardware-control privilege, NOT
read-only monitoring. The daemon runs as root and can change clocks, power
mode and swap. The Fedora daemon reports an external fan profile. Use the
platform services for direct fan control. Clock restoration can still change
which platform service owns the fan. Do not grant it to untrusted accounts.

## Packaging adaptations and limits

- Wheel builds have no host-install hooks. RPM/systemd own the service and group.
- jtop's automatic service installer, interactive repair helpers and pip updater
  are disabled in this RPM variant; use DNF, systemctl and normal user tools.
- State is under `/var/lib/jtop`, mode 0700, rather than `/usr/local/jtop`.
- Upstream catches both missing and failed dpkg queries since 7.3.0.
- No global `/etc/profile.d` hook or fake Ubuntu/L4T identity is installed.
- NVML is an optional Python extra: Xavier's legacy nvgpu does not provide it,
  and upstream already has fallback paths. The NVML extra is not packaged here.
- Upgrades reload unit definitions but do not restart hardware policy.
- The optional Xavier power service runs first when both are enabled, so
  the initial GPU probe does not race the boot-time TPC mask selection.
- Prefer the module EEPROM's named nvmem provider on mainline Tegra. Its
  numeric suffix is dynamic; the BPMP adapter is not the module bus.
  A missing provider falls back to upstream discovery. Both part-number
  and diagnostic queries skip forced SMBus access if the provider is
  ambiguous, bound but unreadable, or enumeration fails.
- Allow ten seconds for the startup clock query, not for clock changes.
- Retain fan speed and RPM telemetry. Ignore saved fan settings and suppress
  direct PWM and thermal governor changes, including restores after clocks
  change. The stock daemon bypasses the Xavier supervisor's ownership lock.

Tests cover imports, CLI entry points, packaging policy and simulated fan
transitions. Native BPMP EMC paths, non-L4T version reporting and coexistence
with the platform services require separate narrow qualification. Starting
the daemon can still restore other saved settings. After upgrades the old
process can continue running until deliberately restarted.

No kernel, image, firmware or existing fan/power policy change is required to
build this package. This recipe does not automatically publish, install or start
anything on the Xavier. It is not yet pinned into the qualified image cohort.
