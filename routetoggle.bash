# bash completion for routetoggle

_routetoggle()
{
	local cur prev words cword
	_init_completion || return

	case "$prev" in
	-m|--mask-file)
		_filedir
		return
		;;
	-b|--backend)
		COMPREPLY=($(compgen -W 'auto route ip' -- "$cur"))
		return
		;;
	-A)
		COMPREPLY=($(compgen -W 'inet inet6' -- "$cur"))
		return
		;;
	esac

	if [[ $cur == -* ]]; then
		COMPREPLY=($(compgen -W '--numeric --extend --fib --cache --backend --table --mask-file --verbose --help --version -n -e -F -C -4 -6 -A -b -t -m -v -h' -- "$cur"))
		return
	fi

	COMPREPLY=($(compgen -W 'list status enable disable apply' -- "$cur"))
}

complete -F _routetoggle routetoggle
