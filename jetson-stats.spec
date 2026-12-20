Name:           jetson-stats
Version:        7.3.0
Release:        1%{?dist}
Summary:        Interactive monitoring and management for NVIDIA Jetson
License:        AGPL-3.0-or-later
URL:            https://github.com/rbonghi/jetson_stats
Source0:        https://files.pythonhosted.org/packages/source/j/jetson-stats/jetson_stats-%{version}.tar.gz
Source1:        jtop.service
Source2:        jtop.sysusers
Source3:        80-jetson-stats.preset
Source4:        test_packaging.py
Source5:        README.md
Patch0:         0001-rpm-managed-integration.patch
Patch2:         0003-native-module-eeprom.patch
Patch3:         0004-clock-query-timeout.patch
Patch4:         0005-context-cleanup.patch
Patch5:         0006-external-fan-control.patch
BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  pyproject-rpm-macros
BuildRequires:  python3-distro
BuildRequires:  python3-smbus2
BuildRequires:  systemd-rpm-macros
Requires:       systemd
Requires:       procps-ng
Requires:       util-linux
Requires:       shadow-utils
Requires:       which
%{?systemd_requires}

%description
jtop provides terminal and Python interfaces for Jetson system statistics and
controls. This package uses RPM-managed system integration. The root daemon is
disabled by default; installing the package does not activate fan or power
policy. Membership in the jtop group permits privileged hardware controls.
Native upstream-kernel telemetry is not yet fully qualified. Direct jtop fan
control is disabled in this build. Use platform services for fan policy.

%prep
echo 'fe8453abcd65ef35bfdf393f111d06164f9b6a5a0a002ed3ce7b738ce356fe7f  %{SOURCE0}' | sha256sum --check --strict -
%autosetup -p1 -n jetson_stats-%{version}
cp %{SOURCE4} test_packaging.py
cp %{SOURCE5} README.fedora.md

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files -l jtop
install -Dpm0644 %{SOURCE1} %{buildroot}%{_unitdir}/jtop.service
install -Dpm0644 %{SOURCE2} %{buildroot}%{_sysusersdir}/jtop.conf
install -Dpm0644 %{SOURCE3} %{buildroot}%{_prefix}/lib/systemd/system-preset/80-jetson-stats.preset
# StateDirectory also creates this at service startup; RPM owns the directory.
install -dm0700 %{buildroot}%{_localstatedir}/lib/jtop

%check
# Only packaging regression tests; never run upstream hardware/control tests.
%{py3_test_envvars} %{python3} -P %{SOURCE4} -v
%pyproject_check_import -t
%{py3_test_envvars} %{buildroot}%{_bindir}/jtop --version
%{py3_test_envvars} %{buildroot}%{_bindir}/jtop --install-service

%pre
%sysusers_create_compat %{SOURCE2}

%post
%systemd_post jtop.service

%preun
%systemd_preun jtop.service

%postun
# Do not restart a root hardware-control daemon during an RPM upgrade.
%systemd_postun jtop.service

%files -f %{pyproject_files}
%doc README.fedora.md
%{_bindir}/jtop
%{_bindir}/jetson_release
%{_bindir}/jetson_config
%{_bindir}/jetson_swap
%{_datadir}/jetson_stats/
%{_unitdir}/jtop.service
%{_sysusersdir}/jtop.conf
%{_prefix}/lib/systemd/system-preset/80-jetson-stats.preset
%attr(0700,root,root) %dir %{_localstatedir}/lib/jtop

%changelog
* Wed Nov 11 2026 Dan Hansen <1077068+danhansen@users.noreply.github.com> - 7.2.2-2
- Treat a missing Debian package manager as unknown L4T, not a startup error

* Wed Nov 11 2026 Dan Hansen <1077068+danhansen@users.noreply.github.com> - 7.2.2-1
- Package upstream release with opt-in RPM-managed service and group
- Use FHS state directory and make optional NVML dependency an extra
- Disable pip/service/profile self-installation in the RPM build
