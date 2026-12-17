# Deduplicate PATH entries while preserving first-seen order (prevents repeated ~/.local/bin).
# shellcheck shell=sh

if [ -n "${PATH:-}" ]; then
  _nido_new_path=""
  _nido_old_ifs="${IFS}"
  IFS=":"
  for _nido_dir in ${PATH}; do
    [ -n "${_nido_dir}" ] || continue
    case ":${_nido_new_path}:" in
      *":${_nido_dir}:"*) ;;
      *) _nido_new_path="${_nido_new_path:+${_nido_new_path}:}${_nido_dir}" ;;
    esac
  done
  IFS="${_nido_old_ifs}"
  if [ -n "${_nido_new_path}" ]; then
    PATH="${_nido_new_path}"
    export PATH
  fi
  unset _nido_new_path _nido_old_ifs _nido_dir
fi
