# Version is injected by packaging/rpm/Makefile via `zfr version`.
# RPM Version cannot contain '-'; use `zfr version -r` (hyphens → '_').
# srcversion is the unsanitized Meson/git version and names the tarball.
%{!?version:%global version 0.0.0}
%{!?srcversion:%global srcversion %{version}}

%global debug_package %{nil}

Name:           net-toggles
Version:        %{version}
Release:        1%{?dist}
Summary:        Toggle utilities for network routing tables

License:        AGPL-3.0-or-later
BuildArch:      noarch
URL:            https://github.com/lenik/net-toggles
Packager:       Lenik (谢继雷) <net-toggles@bodz.net>
Source0:        %{name}-%{srcversion}.tar.xz

BuildRequires:  meson
BuildRequires:  ninja-build
BuildRequires:  python3
BuildRequires:  gettext
BuildRequires:  asciidoctor

Requires:       python3
Requires:       net-tools
Requires:       iproute

%description
net-toggles provides small tools to enable or disable network configuration
entries. The routetoggle program is an ncurses TUI that toggles kernel
routing-table entries, storing disabled routes in /etc/route.mask.

%prep
%setup -q -n %{name}-%{srcversion}

%build
meson setup build \
    --prefix=%{_prefix} \
    --bindir=%{_bindir} \
    --datadir=%{_datadir} \
    --mandir=%{_mandir} \
    --sysconfdir=%{_sysconfdir} \
    --localstatedir=%{_localstatedir} \
    --buildtype=plain
meson compile -C build

%install
meson install -C build --destdir=%{buildroot}

%files
%{_bindir}/routetoggle
%{_bindir}/iftoggle
%{_bindir}/hoststoggle
%{_bindir}/route_core.py
%{_bindir}/route_ops.py
%{_bindir}/route_tui.py
%{_datadir}/bash-completion/completions/routetoggle
%{_mandir}/man1/routetoggle.1*
%{_mandir}/*/man1/routetoggle*.1*
%{_datadir}/locale/*/LC_MESSAGES/net-toggles.mo
%{_datadir}/net-toggles/
%{_datadir}/doc/net-toggles/
%changelog
* Thu Aug 20 2026 Lenik <net-toggles@bodz.net>
- Align spec with debian/control (Meson, AGPL-3.0-or-later).
- Version comes from `zfr version`, the same method meson.build uses.
