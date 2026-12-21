each_script() {
  local script
  {
    rg -0lx --hidden --no-config --no-ignore '# /// script' .mise/tasks ||
      [[ $? == 1 ]]
  } |
    while IFS= read -r -d '' script; do
      "$@" --script "$script" || return
    done
}
