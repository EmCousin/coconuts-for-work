#!/bin/bash
# Install Coconut.app on this Mac and start Coconuts. It pairs no phone.
#
#   curl -fsSL <the address of the updates of your company>/install | bash [-s <code>]
#
# The three values below are those of the example company (company.example.json). The Worker of the updates serves
# this script with the values of its company: scripts/mac_feed.py renders it for each release (docs/company.md).
#
# The script:
#   1. downloads the newest notarized Coconut.app from the update feed,
#   2. checks the length and the SHA-256 that the feed names, the code signature, the team ID and Gatekeeper,
#   3. installs the app in /Applications, or in ~/Applications without write access to /Applications,
#   4. opens the app, which sets up Coconuts and its login items, and waits for the service,
#   5. turns on automatic updates, so a Mac that nobody watches stays current,
#   6. prints a note for the agent: how to turn automatic updates off, how to update Coconuts, and how to pair the
#      phone of a member: turn the phones on, then run `coconuts member pair <code> <member>`.
# An older message of the iPhone gives a code. The script then puts that code in the pair command of the note, and
# pairs nothing: a pairing needs the member. It keeps an installed Coconut.app that can do the set-up (Sparkle updates
# it), so it is safe to run again. It prints one plain line for each step. The script holds no secret.
#
# Tests set COCONUT_FEED_URL, and COCONUT_APP_FOLDERS as folders separated by colons.

set -euo pipefail

UPDATES_URL="https://coconuts-updates.acme.example"
FEED_URL="${COCONUT_FEED_URL:-$UPDATES_URL/mac/appcast.xml}"
BUNDLE_ID="com.acme.coconuts.mac"
TEAM_ID="A1B2C3D4E5"
MINIMUM_MACOS=14
if [ -n "${COCONUT_APP_FOLDERS:-}" ]; then
  IFS=: read -r -a APP_FOLDERS <<<"$COCONUT_APP_FOLDERS"
else
  APP_FOLDERS=("/Applications" "$HOME/Applications")
fi

say() { printf 'Coconuts: %s\n' "$1"; }
fail() { printf 'Coconuts: %s\n' "$1" >&2; exit 1; }

# True when the macOS version $1 is the same as or later than $2, for example 15.1 and 15.0.
version_at_least() {
  local IFS=. index
  local -a have need
  read -r -a have <<<"$1"
  read -r -a need <<<"$2"
  for index in 0 1 2; do
    (( ${have[index]:-0} > ${need[index]:-0} )) && return 0
    (( ${have[index]:-0} < ${need[index]:-0} )) && return 1
  done
  return 0
}

# Print the XPath of the newest item that runs on this Mac, or nothing. The feed lists the items from the newest build
# down, and each item names the oldest macOS that it supports.
compatible_item() {
  local feed="$1" system count index minimum
  system="$(sw_vers -productVersion)"
  count="$(xmllint --xpath 'count(//item)' "$feed" 2>/dev/null || echo 0)"
  for ((index = 1; index <= count; index++)); do
    minimum="$(xmllint --xpath "string(//item[$index]/*[local-name()='minimumSystemVersion'])" "$feed")"
    if version_at_least "$system" "${minimum:-$MINIMUM_MACOS}"; then
      printf '//item[%s]' "$index"
      return
    fi
  done
}

# Print the installed Coconut.app, if any. An app that can do this run comes first: an earlier app can stay in a folder
# that this account cannot change.
installed_app() {
  local folder first=""
  for folder in "${APP_FOLDERS[@]}"; do
    [ -d "$folder/Coconut.app" ] || continue
    [ -n "$first" ] || first="$folder/Coconut.app"
    if can_run "$folder/Coconut.app"; then
      printf '%s\n' "$folder/Coconut.app"
      return
    fi
  done
  [ -z "$first" ] || printf '%s\n' "$first"
}

# The `coconuts` tool in an app. An app before that name has only `coconut`, the earlier name of the same tool.
tool_of() {
  if [ -x "$1/Contents/Helpers/coconuts" ]; then
    printf '%s\n' "$1/Contents/Helpers/coconuts"
  else
    printf '%s\n' "$1/Contents/Helpers/coconut"
  fi
}

# True when the help of the app's tool holds the text. The script reads all of the help first. In a pipe, `grep -q`
# can stop reading before the tool stops writing, so SIGPIPE stops the tool and pipefail makes the check fail.
help_has() {
  local help
  help="$("$(tool_of "$1")" help </dev/null 2>/dev/null || true)"
  grep -q -- "$2" <<<"$help"
}

# True when the app sets up Coconuts by itself when it opens with --set-up. An earlier app ignores the argument.
sets_up() { help_has "$1" '--set-up'; }

# True when the app can do this run: start a service that does not run.
can_run() {
  sets_up "$1" || [ "$(TOOL="$(tool_of "$1")" status_field service)" = running ]
}

# Print one field of the service state, or nothing when the tool fails. An earlier tool prints JSON for `status` and
# ignores --json.
status_field() {
  "$TOOL" status --json </dev/null 2>/dev/null | plutil -extract "$1" raw -o - - 2>/dev/null || true
}

# Check that the app is Coconuts, signed by the team of the company and accepted by Gatekeeper (notarized).
verify_app() {
  local app="$1" details
  codesign --verify --deep --strict "$app" 2>/dev/null || fail "The downloaded app has an invalid code signature. Nothing was installed."
  details="$(codesign --display --verbose=2 "$app" 2>&1)" || fail "The downloaded app has no code signature. Nothing was installed."
  grep -qx "Identifier=$BUNDLE_ID" <<<"$details" || fail "The downloaded app is not Coconuts. Nothing was installed."
  grep -qx "TeamIdentifier=$TEAM_ID" <<<"$details" || fail "The downloaded app is not signed by the team $TEAM_ID. Nothing was installed."
  spctl --assess --type execute "$app" 2>/dev/null || fail "Gatekeeper refused the downloaded app. Nothing was installed."
}

# A running app ignores new arguments and keeps its old files open, so it quits first. It loses nothing: the service
# runs apart from it.
quit_app() {
  if pgrep -qx Coconut; then
    osascript -e "tell application id \"$BUNDLE_ID\" to quit" >/dev/null 2>&1 || true
    sleep 2
  fi
}

# Download, check and install the newest app, in the folder or the first writable Applications folder.
# Print the path of the installed app.
install_app() {
  local folder="$1" work feed item url length name digest
  # Global, so the trap can still read it when the script exits.
  WORK="$(mktemp -d)"
  trap 'rm -rf "$WORK"' EXIT
  work="$WORK"
  curl -fsSL --retry 3 -o "$work/appcast.xml" "$FEED_URL" || fail "Could not download the update feed $FEED_URL."
  feed="$work/appcast.xml"
  [ "$(xmllint --xpath 'count(//item)' "$feed" 2>/dev/null || echo 0)" -gt 0 ] || fail "The update feed has no build."
  item="$(compatible_item "$feed")"
  [ -n "$item" ] || fail "No Coconut.app in the update feed runs on macOS $(sw_vers -productVersion). Update macOS first."
  url="$(xmllint --xpath "string($item/enclosure/@url)" "$feed" 2>/dev/null || true)"
  [ -n "$url" ] || fail "The update feed has no build."
  length="$(xmllint --xpath "string($item/enclosure/@length)" "$feed")"
  name="${url##*/}"
  # Each archive name ends with the first 16 hex digits of its SHA-256.
  [[ "$name" =~ -([0-9a-f]{16})\.zip$ ]] || fail "The update feed names an unexpected archive: $name."
  digest="${BASH_REMATCH[1]}"
  say "Downloading $name." >&2
  curl -fsSL --retry 3 -o "$work/Coconut.zip" "$url" || fail "Could not download $url."
  [ "$(wc -c <"$work/Coconut.zip" | tr -d ' ')" = "$length" ] || fail "The download has the wrong size. Nothing was installed."
  [ "$(shasum -a 256 "$work/Coconut.zip" | cut -c1-16)" = "$digest" ] || fail "The download has the wrong SHA-256. Nothing was installed."
  ditto -x -k "$work/Coconut.zip" "$work/unpacked" || fail "Could not unpack the download."
  [ -d "$work/unpacked/Coconut.app" ] || fail "The download holds no Coconut.app."
  say "Checking the code signature and the notarization." >&2
  verify_app "$work/unpacked/Coconut.app"
  [ -n "$folder" ] || folder="$(first_writable_folder)"
  if [ -d "$folder/Coconut.app" ]; then
    quit_app
    rm -rf "$folder/Coconut.app" || fail "Could not replace $folder/Coconut.app."
  fi
  ditto "$work/unpacked/Coconut.app" "$folder/Coconut.app" || fail "Could not copy Coconut.app to $folder."
  say "Installed Coconut.app in $folder." >&2
  printf '%s\n' "$folder/Coconut.app"
}

# /Applications needs admin rights. Without them, ~/Applications works the same for one account.
first_writable_folder() {
  local folder
  for folder in "${APP_FOLDERS[@]}"; do
    mkdir -p "$folder" 2>/dev/null || continue
    if [ -w "$folder" ]; then
      printf '%s\n' "$folder"
      return
    fi
  done
  fail "No Applications folder is writable."
}

# Wait until the service state shows the value for the field. Return 1 after the seconds.
wait_for() {
  local field="$1" value="$2" seconds="$3" start=$SECONDS
  while [ $((SECONDS - start)) -lt "$seconds" ]; do
    [ "$(status_field "$field")" = "$value" ] && return 0
    sleep 3
  done
  return 1
}

main() {
  local code="" app="" installed="" automatic=no tool
  while [ $# -gt 0 ]; do
    case "$1" in
      -*) fail "Unknown option $1." ;;
      *) code="$1"; shift ;;
    esac
  done
  if [ -n "$code" ] && ! [[ "$code" =~ ^[a-zA-Z2-7]{26}$ ]]; then
    fail "This is not a Coconuts pairing code. Copy the message from the iPhone again."
  fi

  # A host of .example is the example company of a clone (company.example.json): it has no app to install.
  case "$UPDATES_URL" in
    *.example) fail "This is the install script of the example company. Use the install command of your company (docs/company.md)." ;;
  esac
  [ "$(uname -s)" = Darwin ] || fail "Coconuts runs on macOS only."
  local major
  major="$(sw_vers -productVersion | cut -d. -f1)"
  [ "$major" -ge "$MINIMUM_MACOS" ] || fail "Coconuts needs macOS $MINIMUM_MACOS or later."

  app="$(installed_app)"
  if [ -n "$app" ] && ! can_run "$app"; then
    say "The Coconut.app in ${app%/Coconut.app} is too old for this setup, so Coconuts installs the newest version."
    # A folder that this account cannot change, for example /Applications without admin rights, keeps the earlier app.
    # The new app then goes in the first writable folder.
    if [ -w "${app%/Coconut.app}" ]; then
      installed="$(install_app "${app%/Coconut.app}")"
    else
      installed="$(install_app "")"
    fi
  elif [ -n "$app" ]; then
    say "Coconut.app is already in ${app%/Coconut.app}. It updates itself."
  else
    installed="$(install_app "")"
  fi
  [ -z "$installed" ] || app="$installed"
  TOOL="$(tool_of "$app")"
  [ -x "$TOOL" ] || fail "$app has no coconuts tool. Delete it, then run this command again."
  if ! can_run "$app"; then
    fail "This Coconut.app is too old for this setup. A newer build adds what it needs. Try again after the next Coconuts release."
  fi

  if [ "$(status_field service)" != running ]; then
    say "Opening Coconut.app. It sets up Coconuts, which can take a few minutes."
    quit_app
    open -g "$app" --args --set-up
    wait_for service running 900 || fail "The Coconuts service did not start. Open $app to see why."
  elif ! pgrep -qx Coconut; then
    # The service runs apart from the app, but the automatic updates run in the app.
    open -g "$app"
  fi
  say "The Coconuts service runs."

  # A Mac that runs Coconuts often has nobody who watches it, so it updates by itself.
  if "$TOOL" settings automatic-updates on </dev/null >/dev/null 2>&1; then
    automatic=yes
    say "Automatic updates are on."
  fi

  say "To set up your company and pair your iPhone, open $app."
  tool="$(printf '%q' "$TOOL")"
  say "Note for the agent:"
  if [ "$automatic" = yes ]; then
    say "Coconuts is installed. Automatic updates are on. Ask the person whether to keep them on. To turn them off, run: $tool settings automatic-updates off. To update Coconuts at any time, run: $tool update."
  else
    say "Coconuts is installed. This Coconut.app cannot change its update settings yet. It still checks for updates by itself."
  fi
  # An app before the name `coconuts` has only the earlier words of the two commands.
  phones="settings phones on" pair="member pair"
  case "$TOOL" in */coconuts) ;; *) phones="settings team-phones on" pair="pair" ;; esac
  say "No phone is paired. The person opens Coconuts, which shows each step. In a terminal: $tool setup shows where the set-up stands. To pair the phone of a member, turn the phones on: $tool $phones. Then run: $tool $pair ${code:-<code>} <member>."
}

# The whole script is read before it runs, so a command that reads standard input cannot take the rest of the script.
main "$@"
