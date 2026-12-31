#!/usr/bin/env sh
# Start (or update) the app on an instabox.sh machine. Run it on the machine,
# from anywhere inside the checkout:
#
#   sh scripts/instabox/up.sh
#
# It prepares the data folder on the persistent disk, checks the settings that
# matter on a hosted machine, builds the image and starts the two containers.
# It never prints a value from .env. See docs/DEPLOY_INSTABOX.md.
set -eu

cd "$(dirname "$0")/../.."

DATA_DIR="${SEO_YT_DATA_DIR:-/data/seo-yt/data}"
# The container runs as this user (see Dockerfile); it must own the data folder.
APP_UID=10001

fail() {
    echo "up.sh: $1" >&2
    exit 1
}

# The value of one setting in .env, without quotes or a trailing carriage return.
setting() {
    sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r' | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'\$/\1/"
}

[ -f .env ] || fail "there is no .env here. Copy .env.example to .env and fill it in first."
command -v docker >/dev/null 2>&1 || fail "docker was not found on this machine."
docker compose version >/dev/null 2>&1 || fail "'docker compose' was not found on this machine."

[ -n "$(setting WIN_ENGINE_ADMIN_API_TOKEN)" ] \
    || fail "WIN_ENGINE_ADMIN_API_TOKEN is empty. The scheduled collector run needs it."
case "$(setting WIN_ENGINE_ALLOWED_HOSTS)" in
    *instabox*) ;;
    *) fail "WIN_ENGINE_ALLOWED_HOSTS does not name the machine's public host (8000-<id>.instabox.tech). The app would refuse every visit." ;;
esac
case "$(setting WIN_ENGINE_ALLOWED_HOSTS)" in
    *127.0.0.1*) ;;
    *) fail "WIN_ENGINE_ALLOWED_HOSTS must also keep 127.0.0.1, for the check at the end of this script." ;;
esac
case "$(setting WIN_ENGINE_YOUTUBE_OAUTH_REDIRECT_URI)" in
    https://*instabox*/oauth/youtube/callback | "") ;;
    *) fail "WIN_ENGINE_YOUTUBE_OAUTH_REDIRECT_URI still points at another address. Use https://8000-<id>.instabox.tech/oauth/youtube/callback." ;;
esac
case "$(setting WIN_ENGINE_CLOUD_SYNC_ENABLED)" in
    true | True | TRUE | 1 | yes) fail "WIN_ENGINE_CLOUD_SYNC_ENABLED is on. There is no cloud database for it here; set it to false." ;;
esac

case "$(setting WIN_ENGINE_SEARCH_SUGGEST_ENABLED)" in
    false | False | FALSE | 0 | no) ;;
    *)
        echo "Note: WIN_ENGINE_SEARCH_SUGGEST_ENABLED is not false. The suggestion lookup is not a documented API;"
        echo "      docs/DEPLOY_INSTABOX.md explains why it is better turned off on this machine."
        ;;
esac

# .env holds keys: only this user may read it.
chmod 600 .env

if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
$SUDO mkdir -p "$DATA_DIR"
$SUDO chown -R "$APP_UID:$APP_UID" "$DATA_DIR"

SEO_YT_DATA_DIR="$DATA_DIR" docker compose -f compose.yaml -f compose.instabox.yaml up -d --build

echo "Waiting for the app to answer..."
tries=0
until curl -fsS -o /dev/null http://127.0.0.1:8000/health; do
    tries=$((tries + 1))
    if [ "$tries" -ge 30 ]; then
        fail "the app did not answer on port 8000 within a minute. Look at: docker logs youtube-win-engine"
    fi
    sleep 2
done

echo "The app is running. Data folder: $DATA_DIR"
echo "If the port is not published yet, publish it as private from your own computer:"
echo "  instabox port publish <machine> 8000 --private"
