project(
    'net-toggles',
    version: run_command(
        'sh',
        '-c', '''
        v=$(
            command -v zfr >/dev/null 2>&1 && zfr version 2>/dev/null || true
        )
        if [ -z "$v" ] && [ -f VERSION ]; then
            v=$(head -n1 VERSION | tr -d '\r')
            v=${v#v}
        fi
        if [ -z "$v" ]; then
            v="0.0.0" # FIXED TO 0.0.0, DO NOT MODIFY
        fi
        printf '%s' "$v"
        ''',
        check: false,
    ).stdout().strip(),
    license: 'AGPL-3.0-or-later',
)

project_author = 'Lenik'
project_email = 'net-toggles@bodz.net'
project_year = 2026

py = import('python').find_installation('python3')
fs = import('fs')
asciidoctor = find_program('asciidoctor', required: true)

prefix = get_option('prefix')
bindir = prefix / get_option('bindir')
datadir = prefix / get_option('datadir')
localedir = prefix / get_option('localedir')
mandir = prefix / get_option('mandir')
pkgdocdir = datadir / 'doc' / meson.project_name()
pkgdatadir = datadir / meson.project_name()

subdir('po')

app_conf = configuration_data()
app_conf.set('VERSION', meson.project_version())

foreach app : ['routetoggle', 'iftoggle', 'hoststoggle']
    configure_file(
        input: 'src' / (app + '.py.in'),
        output: app,
        configuration: app_conf,
        install: true,
        install_dir: bindir,
        install_mode: 'rwxr-xr-x',
    )
endforeach

foreach mod : ['route_core', 'route_ops', 'route_tui']
    custom_target(
        mod,
        input: 'src' / (mod + '.py'),
        output: mod + '.py',
        command: ['cp', '@INPUT@', '@OUTPUT@'],
        build_by_default: true,
        install: true,
        install_dir: bindir,
    )
endforeach

install_data(
    'routetoggle.bash',
    install_dir: datadir / 'bash-completion' / 'completions',
    rename: 'routetoggle',
)

install_data(
    'systemd/routetoggle-mask.service',
    install_dir: pkgdatadir / 'systemd',
)

install_data(
    [
        'LICENSE',
        'README.md',
        'README-zh_CN.md',
        'TODO.md',
    ],
    install_dir: pkgdocdir,
)

custom_target(
    'routetoggle-man',
    input: 'man/routetoggle.adoc',
    output: 'routetoggle.1',
    command: [
        asciidoctor,
        '-b', 'manpage',
        '-a', 'project-version=' + meson.project_version(),
        '-a', 'project-year=@0@'.format(project_year),
        '-a', 'project-author=' + project_author,
        '-a', 'project-email=' + project_email,
        '-o', '@OUTPUT@',
        '@INPUT@',
    ],
    build_by_default: true,
    install: true,
    install_dir: mandir / 'man1',
)

foreach lang : ['ar', 'de', 'es', 'fr', 'it', 'ja', 'ko', 'zh_CN']
    custom_target(
        'routetoggle-man-' + lang,
        input: 'man' / lang / 'routetoggle.adoc',
        output: 'routetoggle-' + lang + '.1',
        command: [
            asciidoctor,
            '-b', 'manpage',
            '-a', 'project-version=' + meson.project_version(),
            '-a', 'project-year=@0@'.format(project_year),
            '-a', 'project-author=' + project_author,
            '-a', 'project-email=' + project_email,
            '-o', '@OUTPUT@',
            '@INPUT@',
        ],
        build_by_default: true,
        install: true,
        install_dir: mandir / lang / 'man1',
    )
endforeach

test(
    'python-unit',
    py,
    args: ['-m', 'unittest', 'discover', '-s', (meson.project_source_root() / 'tests'), '-p', 'test_*.py'],
    env: [
        'PYTHONPATH=' + (meson.project_source_root() / 'src'),
        'NET_TOGGLES_LOCALEDIR=' + (meson.project_build_root() / 'po'),
    ],
)

run_target(
    'posync',
    command: [
        find_program('zfr'),
        'translate',
        '--sync',
        '-C', meson.project_source_root(),
    ],
)

run_target(
    'look',
    command: [
        find_program('zfr'),
        'build',
        '--look',
        '-C', meson.project_source_root(),
        '-b', meson.project_build_root(),
    ],
)

run_target(
    'install-symlinks',
    command: [
        'bash',
        meson.project_source_root() / 'scripts' / 'install-symlinks.sh',
        meson.project_source_root(),
        meson.project_build_root(),
    ],
)

run_target(
    'uninstall-symlinks',
    command: [
        'bash',
        meson.project_source_root() / 'scripts' / 'uninstall-symlinks.sh',
        meson.project_source_root(),
        meson.project_build_root(),
    ],
)
