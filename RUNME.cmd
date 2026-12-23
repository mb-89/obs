:<<"::SH"
@echo off
setlocal
rem RUNME, for cmd, PowerShell and sh in one file. Its documentation is below the line ::SH, where the sh part starts.
rem This part runs on Windows only: it finds the bash of Git for Windows, installs Git when it is missing, and gives
rem that bash this same file. No labels here: cmd can miss a label in a file with LF line ends.
set "bash="
for %%i in (1 2) do if not defined bash (
  for %%r in ("%ProgramW6432%\Git" "%ProgramFiles%\Git" "%LocalAppData%\Programs\Git") do if exist "%%~r\bin\bash.exe" set "bash=%%~r\bin\bash.exe"
  if not defined bash for /f "delims=" %%g in ('git --exec-path 2^>nul') do if exist "%%~g\..\..\..\bin\bash.exe" set "bash=%%~fg\..\..\..\bin\bash.exe"
  if %%i==1 if not defined bash (
    >&2 echo RUNME: installing Git: winget install --id Git.Git -e --source winget
    >"%TEMP%\RUNME.log" 2>&1 winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements <nul
  )
)
if not defined bash (
  >&2 type "%TEMP%\RUNME.log"
  >&2 echo RUNME: refused: Git for Windows is missing and winget did not bring it; remedy: install Git, then run RUNME again
  exit /b 2
)
rem The words go over in a variable: the bash would expand a * and change quotes. The last line is one line, since an
rem update may replace this file while it runs. Its !errorlevel! is the exit code of the tool.
set "me=%~f0"
set "me=%me:\=/%"
set RUNME_LINE=%*
setlocal EnableDelayedExpansion
"!bash!" "!me!" & exit /b !errorlevel!
::SH
# RUNME starts the tool in this folder: it installs the programs that are missing, prepares the tool, and runs it with
# every word you typed, in your folder. RUNME is the same file in every project. The project says what to do in the
# section runme: of the se.yaml beside it:
#   runme:
#     need: git uv                 programs the tool needs; RUNME installs a missing one
#     prepare: node build.js       runs before each start, in this folder
#     run: node $here/tool.js      the tool: one program with its first words
# Only run: is required. Each key is one line: two spaces, the key, a colon, a space and plain text. RUNME refuses all
# other YAML there. Put a longer command in a script.
# Both lines are for sh, with one rule: a variable is one word without quotes, and a * stays a *. $here is this folder.
# Another start may read the tool while prepare: runs. So prepare: is quick and writes nothing when nothing changed, it
# puts a new file in its place with mv, and it does not change what git tracks. In an install and an update it finds
# RUNME_WORD=install, else RUNME_WORD is empty: there it can put parts of the tool in other places.
# Two first words are RUNME's own: install (install and prepare, do not run the tool) and update (take the new version of
# the tool and install it; --dry-run only says what it would take, also when the installed tool is of the commit after it).
# Once a day RUNME looks too, in the background, and the next start tells you: never in CI, without a terminal, or with RUNME_NO_CHECK=1.
_cr=
[ -z "$_cr" ] || { echo "RUNME: refused: RUNME.cmd has Windows line ends; remedy: add the line /RUNME.cmd text eol=lf to .gitattributes and take the file again" >&2; exit 2; } #
{ # sh reads this block to its end before it starts, so the file may change while it runs
set -eu
_version=2
_source=https://github.com/mb-89/runme
_die() { echo "RUNME: refused: $1; remedy: $2" >&2; exit 2; }
_has() { command -v "$1" >/dev/null 2>&1; }
_me=$0
while [ -h "$_me" ]; do
  _to=$(readlink "$_me")
  case $_to in /*) ;; *) _to=$(dirname "$_me")/$_to ;; esac
  _me=$_to
done
here=$(CDPATH='' cd -- "$(dirname -- "$_me")" && pwd)
PATH="$PATH:${HOME-}/.local/bin" # uv goes there
_pm= _word=
case $(uname -s) in
  MINGW* | MSYS*)
    _pm=winget here=$(cygpath -m "$here")
    # The words of the batch part, split as Windows programs split them.
    [ -z "${RUNME_LINE-}" ] || eval "set -- $(awk 'BEGIN { s = ENVIRON["RUNME_LINE"]; q = "\047"
      for (i = 1; i <= length(s); i++) { c = substr(s, i, 1)
        if (c == "\\") { b++; a = a c; on = 1; continue }
        if (c == "\"") { a = substr(a, 1, length(a) - int((b + 1) / 2)); on = 1
          if (b % 2) a = a c; else if (open && substr(s, i + 1, 1) == c) { a = a c; i++ } else open = !open }
        else if (open || c != " " && c != "\t") { a = a c; on = 1 }
        else if (on) { gsub(q, q "\"" q "\"" q, a); printf "%s ", q a q; a = ""; on = 0 }
        b = 0 }
      if (on) { gsub(q, q "\"" q "\"" q, a); print q a q } }')"
    unset RUNME_LINE
    export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*' ;; # or a word such as /x becomes a path
  *) for _p in brew dnf apt-get; do ! _has $_p || _pm=$_p; done ;;
esac
export here

_news=${XDG_CACHE_HOME:-${HOME-}/.cache}/runme/$(printf %s "$here" | cksum | tr ' ' -) # what the last look found
_ask() { # <address> <ref>: that ref there; asks nobody for a password, and gives up on a silent server
  GIT_TERMINAL_PROMPT=0 GIT_ASKPASS='' GCM_INTERACTIVE=never GIT_HTTP_LOW_SPEED_LIMIT=1 GIT_HTTP_LOW_SPEED_TIME=10 \
    GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-$(git config core.sshCommand || echo ssh)} -oBatchMode=yes -oConnectTimeout=10" \
    git ls-remote "$1" "$2" </dev/null
}
_newest() { # the newest commit of the branch this clone follows, or -
  _new= && cd "$here" && [ ! -e .git ] || set -- $(git for-each-ref --format='%(upstream:remotename) %(upstream:remoteref)' "$(git symbolic-ref -q HEAD || echo -)")
  [ $# != 2 ] || _new=$(_ask "$1" "$2" | awk -v ref="$2" '$2 == ref { print $1 }')
  echo "${_new:--}"
}
_day() { TZ=UTC git show -s --date=format-local:%Y-%m-%d --format=%cd "$1"; } # of a commit
_offer() ( # <commit> [<commit>]: says that update can take the first; not when the second, or HEAD, has it, or somebody works here
  [ "$1" != - ] && cd "$here" && set -- "$1" "${2:-$(git rev-parse HEAD)}" && ! git merge-base --is-ancestor "$1" "$2" && git diff --quiet HEAD && [ -z "$(git rev-list -n 1 '@{u}..')" ] || exit 0
  _new=$(_day "$1") || :; _old=$(_day "$2") || : # without a fetch this clone has no day of the first
  echo "RUNME: this tool has a newer version${_new:+, of $_new}${_old:+; this one is of $_old}; to take it: RUNME.cmd update"
) 2>/dev/null
_tell() { # what is still new now
  _new=$(cat "$_news") && rm -f "$_news" || return
  _offer "${_new% *}"
  _new=${_new#* }
  [ "${_new:-0}" -le $_version ] || [ "$_new" = "$(cat "$_news.told")" ] || {
    echo "$_new" >"$_news.told" && echo "RUNME: version $_new of RUNME is out, this is $_version; for the maintainer of this tool: $_source"; }
}

case "${1-}:$#:${2-}" in
  install:1: | update:1:) _word=$1 ;;
  update:2:--dry-run | update:3:--dry-run) _offer "$(_newest)" "${3-}"; exit ;;
  install:* | update:*) _die "the words are install, update and update --dry-run" "write one of them; every other first word goes to the tool" ;;
esac
if [ "$_word" = update ]; then
  cd "$here" && [ -e .git ] || _die "this folder is not the top folder of a git clone" "take the new version the way you took this one"
  _old=$(git rev-parse --short HEAD) _new=$(git diff --name-only HEAD | tr '\n' ' ')
  [ -z "$_new" ] || _die "these files are changed in this clone: $_new" "commit them, or put them away (git stash)"
  trap 'git reset -q --hard "$_old"' EXIT
  trap 'exit 1' HUP INT TERM
  git pull -q --ff-only || _die "git could not take the new version; this clone is as it was" "read git's message above"
  sh RUNME.cmd install || _die "the new version did not get ready; this clone is as it was" "read the message above, or try again later"
  trap - EXIT
  echo "RUNME: this tool is now of $(_day HEAD)" >&2
  exit
fi

[ -f "$here/se.yaml" ] || _die "there is no se.yaml (not .yml) beside RUNME, in $here" "write one with a section runme: and in it a line run: (see the head of RUNME.cmd)"
_section=$(LC_ALL=C awk '
  function no(why, remedy) { bad = "se.yaml, line " NR ": " why "; remedy: " remedy; exit }
  NR == 1 { sub(/^\357\273\277/, "") }
  { sub(/\r$/, "") }
  /^[ \t]*(#|$)/ { next }
  /^[^ \t]/ { on = 0 }
  /^["\047]?runme["\047]?[ \t]*:/ {
    if ($0 !~ /^runme:[ \t]*$/ && $0 !~ /^runme:[ \t]+#/) no("RUNME cannot read this section", "write only runme: on this line, and each key on its own line below it")
    if (found++) no("this is a second section runme:", "keep one")
    on = 1; next }
  !on { next }
  !/^  [^ \t:]+: +[^ ]/ { no("this is no line of the form \"  key: text\"", "write two spaces, the key, a colon, a space and the text, all on one line") }
  { key = $1; sub(/:$/, "", key); text = $0; sub(/^[^:]*: +/, "", text); sub(/ +$/, "", text) }
  key !~ /^(need|prepare|run)$/ { no("RUNME does not know the key " key, "use need, prepare or run") }
  key in seen { no("the key " key " is there twice", "keep one") }
  text !~ /^[A-Za-z0-9_.\/$]/ || text ~ /[\001-\037\177]|: | #|:$/ { no("RUNME reads only plain text: no quotes at the start, no list, no block, no \": \", no tab and no comment after the text", "write it plainly, or put the command in a script and name the script here") }
  key == "need" && text ~ /[^A-Za-z0-9._+ -]/ { no("need: takes only names of programs", "write them with a space between, such as need: git node") }
  key == "run" && text ~ /[;&|]|^([A-Za-z0-9_]+=|cd |exec )/ { no("run: takes one program with its first words", "put the rest into prepare: or a script; for a variable write env NAME=value and the program") }
  { seen[key]; out = out key "=" text "\n" }
  END {
    if (!bad && !found) bad = "se.yaml has no section runme:; remedy: add the line runme: and below it a line \"  run: \" with the command of the tool, and save the file as UTF-8"
    if (!bad && !("run" in seen)) bad = "the section runme: of se.yaml has no line run:; remedy: add a line \"  run: \" with the command of the tool"
    if (bad) { print bad; exit 2 }
    printf "%s", out }' "$here/se.yaml") || { echo "RUNME: refused: $_section" >&2; exit 2; }
_value() { printf '%s\n' "$_section" | sed -n "s/^$1=//p"; }

_recipe() { # <program>: the command that installs it here, or nothing
  _p=$1
  case $_pm:$1 in
    winget:git) _p=Git.Git ;; winget:go) _p=GoLang.Go ;; winget:uv) _p=astral-sh.uv ;;
    winget:node | winget:npm) _p=OpenJS.NodeJS.LTS ;;
    apt-get:go) _p=golang-go ;; dnf:go) _p=golang ;; apt-get:node | dnf:node) _p=nodejs ;; brew:npm) _p=node ;;
    brew:uv) ;; *:uv) echo 'curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$HOME/.local/bin" sh'; return ;;
    winget:*) return ;;
  esac
  _sudo=
  [ "$(id -u)" = 0 ] || if [ -t 2 ]; then _sudo="sudo "; else _sudo="sudo -n "; fi
  case $_pm in
    winget) echo "winget install --id $_p -e --source winget --accept-package-agreements --accept-source-agreements" ;;
    brew) echo "brew install $_p" ;;
    dnf) echo "${_sudo}dnf install -y -q $_p" ;;
    apt-get) # a fresh machine has no package list; another start may hold the lock
      _p="${_sudo}env DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 install -y -q $_p"
      echo "$_p || { ${_sudo}apt-get update -q; $_p; }" ;;
  esac
}
# An installer of Windows changes the PATH of the next terminal only: this takes it now, also for an old terminal.
_path() { [ "$_pm" != winget ] || PATH="$PATH:$(cygpath -p "$(powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')" </dev/null | tr -d '\r')")"; }
_get() { # <program>: installs it
  _how=$(_recipe "$1")
  [ -n "$_how" ] || _die "$1 is missing and RUNME knows no way to install it here" "install $1, then run RUNME again"
  case $_how in curl*) _has curl || (_get curl) || exit ;; esac
  echo "RUNME: installing $1: $_how" >&2
  _said=$(sh -c "$_how" </dev/null 2>&1) || :
  _path
  _has "$1" || { printf '%s\n' "$_said" >&2; _die "$1 is still missing" "read the message above; run RUNME again, or install $1 yourself"; }
}
for _p in $(_value need); do _has "$_p" || { _path; _has "$_p"; } || _get "$_p"; done
_prepare=$(_value prepare)
[ -z "$_prepare" ] || (cd "$here" && RUNME_WORD=${_word:+install} sh -fc "IFS=; $_prepare") </dev/null >&2 ||
  _die "the prepare line of se.yaml failed: $_prepare" "read the message above"
[ -z "$_word" ] || exit 0

if [ -t 2 ] && [ -z "${CI-}${RUNME_NO_CHECK-}" ] && _has git; then
  [ ! -e "$_news" ] || (_tell 2>/dev/null) >&2 || :
  _today=$(date +%Y-%m-%d)
  if [ "$(cat "$_news.day" 2>/dev/null)" != "$_today" ] && (mkdir -p "${_news%/*}" && echo "$_today" >"$_news.day") 2>/dev/null; then
    # Of nobody and deaf to HUP: the tool does not get it as a child, and it lives on when the terminal closes.
    (trap '' HUP; (echo "$(_newest) $(_ask "$_source" 'refs/tags/v*' | cut -f 2 | sed -n 's|^refs/tags/v\([0-9]\{1,4\}\)$|\1|p' | sort -n | tail -n 1)" >"$_news.new" && mv -f "$_news.new" "$_news") </dev/null >/dev/null 2>&1 &)
  fi
fi
_run=$(_value run)
set -f +u
IFS=
eval "exec $_run \"\$@\""
}
