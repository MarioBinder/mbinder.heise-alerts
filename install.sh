#!/usr/bin/env bash
set -euo pipefail

plugin_id=mbinder.heise-alerts
repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
plugin_dir="$HOME/.config/omarchy/plugins/$plugin_id"
desktop_file="$plugin_id.desktop"
applications_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

fail() {
  printf 'install.sh: %s\n' "$*" >&2
  exit 1
}

cancel() {
  printf 'Installation cancelled.\n' >&2
  exit 130
}

position=
pin=
while (( $# )); do
  case "$1" in
    --position)
      [[ -z $position && ${2:-} =~ ^(left|center|right)$ ]] ||
        fail 'Use --position left, center, or right once.'
      position=$2
      shift 2
      ;;
    --pin|--no-pin)
      [[ -z $pin ]] || fail 'Choose either --pin or --no-pin.'
      pin=${1#--}
      shift
      ;;
    -h|--help)
      printf 'Usage: %s [--position left|center|right] [--pin|--no-pin]\n' "$0"
      exit 0
      ;;
    *) fail "Unknown option: $1" ;;
  esac
done

if [[ -z $position || -z $pin ]]; then
  [[ -t 0 && -t 1 ]] || fail 'Pass --position and either --pin or --no-pin outside a terminal.'
  command -v gum >/dev/null || fail 'Install gum or use the placement flags.'
  trap cancel INT

  if [[ -z $position ]]; then
    position=$(gum choose --header 'Position in the Omarchy bar' --label-delimiter : \
      --selected right 'Left:left' 'Center:center' 'Right:right') || cancel
    [[ $position =~ ^(left|center|right)$ ]] || cancel
  fi
  if [[ -z $pin ]]; then
    pin=$(gum choose --header 'Pin to the Omarchy bar?' --label-delimiter : \
      --selected pin 'Yes, pin it:pin' 'No, use the tray drawer:no-pin') || cancel
    [[ $pin == pin || $pin == no-pin ]] || cancel
  fi

  trap - INT
fi

command -v omarchy >/dev/null || fail 'Run this installer from Omarchy.'
command -v git >/dev/null || fail 'Git is required.'
command -v jq >/dev/null || fail 'jq is required.'

manifest_has_widget() {
  jq -e --arg id "$plugin_id" \
    '.id == $id and ((.kinds // []) | index("bar-widget") != null)' >/dev/null
}

if [[ -e $plugin_dir || -L $plugin_dir ]]; then
  [[ -d $plugin_dir/.git ]] || fail 'The installed plugin is not Git-managed.'
  manifest_has_widget < "$plugin_dir/manifest.json" ||
    fail 'Update the installed plugin before changing its bar placement.'
else
  git -C "$repo_dir" show HEAD:manifest.json | manifest_has_widget ||
    fail 'The checkout must contain a committed bar widget.'
  git -C "$repo_dir" cat-file -e "HEAD:$desktop_file" ||
    fail 'The checkout must contain the committed launcher entry.'

  origin=$(git -C "$repo_dir" config --local --get remote.origin.url || true)
  github_url='^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+$'
  if [[ ! $origin =~ $github_url ]]; then
    origin=https://github.com/MarioBinder/mbinder.heise-alerts.git
  fi

  omarchy plugin add "$repo_dir" --yes
  git -C "$plugin_dir" remote set-url origin "$origin"
  if [[ $origin == https://github.com/* &&
        $(git -C "$repo_dir" config --local --get credential.https://github.com.helper || true) == '!gh auth git-credential' ]]; then
    git -C "$plugin_dir" config --local credential.https://github.com.helper '!gh auth git-credential'
  fi

  discovered=false
  for (( attempt = 0; attempt < 40; attempt++ )); do
    if omarchy plugin list --json | jq -e --arg id "$plugin_id" 'any(.[]; .id == $id)' >/dev/null; then
      discovered=true
      break
    fi
    sleep 0.05
  done
  [[ $discovered == true ]] || fail 'Omarchy did not discover the installed plugin.'
fi

[[ -r $plugin_dir/$desktop_file ]] || fail 'The installed plugin is missing its launcher entry.'
section=$position
[[ $pin == pin ]] || section=tray
omarchy plugin enable "$plugin_id" --section "$section"
install -Dm0644 -- "$plugin_dir/$desktop_file" "$applications_dir/$desktop_file"
