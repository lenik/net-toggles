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
	esac

	if [[ $cur == -* ]]; then
		COMPREPLY=($(compgen -W '--numeric --extend --fib --cache --mask-file --verbose --help --version -n -e -F -C -m -v -h' -- "$cur"))
		return
	fi
}

complete -F _routetoggle routetoggle
