#!/bin/bash
#
# Demarrage de TalentMatch : Neo4j (systemd), FastAPI (port 8000) et
# Streamlit (port 8501). Les services deja demarres sont reutilises.
# Les identifiants Neo4j sont lus dans .env (ou dans l'environnement) par
# app/config.py : aucun secret n'est ecrit dans ce script.

# Dossier du projet = dossier contenant ce script (fonctionne aussi depuis
# un clone place ailleurs que dans $HOME).
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR" || exit 1

echo "======================================"
echo "   Demarrage du projet Matching"
echo "======================================"

# Le processus du fichier PID existe-t-il et correspond-il a la commande ?
# (ps fonctionne aussi pour les processus d'un autre utilisateur, contrairement
# a "kill -0" qui echoue alors avec "Operation not permitted".)
pid_is_running() {
    local pid_file=$1
    local pattern=$2
    local pid

    [ -f "$pid_file" ] || return 1
    pid=$(cat "$pid_file" 2>/dev/null)
    [[ "$pid" =~ ^[0-9]+$ ]] || return 1
    ps -p "$pid" -o args= 2>/dev/null | grep -q -- "$pattern"
}

port_is_open() {
    ss -ltnH | grep -q ":$1 "
}

# Attendre qu'un port soit disponible. Si un fichier PID est fourni et que
# le processus s'arrete pendant l'attente, l'echec est signale immediatement.
wait_for_port() {
    local port=$1
    local name=$2
    local pid_file=$3
    local pattern=$4

    for i in {1..60}; do
        if port_is_open "$port"; then
            echo "$name est disponible sur le port $port."
            return 0
        fi
        if [ -n "$pid_file" ] && ! pid_is_running "$pid_file" "$pattern"; then
            echo "ERREUR : le processus $name s'est arrete."
            return 1
        fi
        sleep 2
    done

    echo "ERREUR : $name ne demarre pas sur le port $port."
    return 1
}

show_log() {
    echo "Dernieres lignes de $1 :"
    tail -n 20 "$1" 2>/dev/null
}

# 1. Demarrer et verifier Neo4j
echo "[1/3] Verification de Neo4j..."

if ! systemctl is-active --quiet neo4j; then
    echo "Tentative de demarrage de Neo4j..."

    if ! sudo systemctl start neo4j; then
        echo "Le demarrage normal a echoue."

        PID_FILE="/var/lib/neo4j/run/neo4j.pid"

        # Nettoyage uniquement si aucun processus ne correspond au PID
        # et si aucun port Neo4j n'est ouvert.
        if sudo test -f "$PID_FILE"; then
            OLD_PID=$(sudo cat "$PID_FILE")

            if [[ "$OLD_PID" =~ ^[0-9]+$ ]] && ! ps -p "$OLD_PID" >/dev/null 2>&1; then
                echo "Ancien PID detecte : $OLD_PID"

                if ! ss -ltnH | grep -Eq ':(7474|7687) '; then
                    echo "Suppression du PID obsolete..."
                    sudo rm -f "$PID_FILE"
                    sudo systemctl reset-failed neo4j
                    sudo systemctl start neo4j || {
                        echo "ERREUR : impossible de redemarrer Neo4j."
                        exit 1
                    }
                fi
            fi
        fi
    fi
fi

# Attendre que les deux ports Neo4j soient ouverts
wait_for_port 7474 "Neo4j HTTP" || exit 1
wait_for_port 7687 "Neo4j Bolt" || exit 1

# 2. Demarrer FastAPI
echo "[2/3] Verification de FastAPI..."

# Verifie que NEO4J_URI, NEO4J_USER et NEO4J_PASSWORD sont definis.
PROJECT_DIR="$PROJECT_DIR" "$PROJECT_DIR/.venv/bin/python" -c "
import os, sys
sys.path.insert(0, os.environ['PROJECT_DIR'])
from app.config import ConfigurationError, get_neo4j_settings
try:
    get_neo4j_settings()
except ConfigurationError as erreur:
    sys.exit(f'ERREUR : {erreur}')
" || exit 1

API_PID_FILE="$PROJECT_DIR/api.pid"
API_PATTERN="uvicorn app.main:app"

if port_is_open 8000; then
    echo "FastAPI deja en ecoute sur le port 8000 : reutilise."
elif pid_is_running "$API_PID_FILE" "$API_PATTERN"; then
    echo "FastAPI est deja en cours de demarrage (PID $(cat "$API_PID_FILE"))."
else
    nohup "$PROJECT_DIR/.venv/bin/uvicorn" app.main:app \
        --host 127.0.0.1 --port 8000 \
        > "$PROJECT_DIR/api.log" 2>&1 &

    echo $! > "$API_PID_FILE"
fi

if port_is_open 8000; then
    wait_for_port 8000 "FastAPI"
else
    wait_for_port 8000 "FastAPI" "$API_PID_FILE" "$API_PATTERN"
fi || {
    show_log "$PROJECT_DIR/api.log"
    exit 1
}

# 3. Demarrer Streamlit
echo "[3/3] Verification de Streamlit..."

STREAMLIT_PID_FILE="$PROJECT_DIR/streamlit.pid"
STREAMLIT_PATTERN="streamlit run streamlit_app.py"

if port_is_open 8501; then
    echo "Streamlit deja en ecoute sur le port 8501 : reutilise."
elif pid_is_running "$STREAMLIT_PID_FILE" "$STREAMLIT_PATTERN"; then
    echo "Streamlit est deja en cours de demarrage (PID $(cat "$STREAMLIT_PID_FILE"))."
else
    nohup "$PROJECT_DIR/.venv/bin/streamlit" run streamlit_app.py \
        --server.port 8501 \
        > "$PROJECT_DIR/streamlit.log" 2>&1 &

    echo $! > "$STREAMLIT_PID_FILE"
fi

if port_is_open 8501; then
    wait_for_port 8501 "Streamlit"
else
    wait_for_port 8501 "Streamlit" "$STREAMLIT_PID_FILE" "$STREAMLIT_PATTERN"
fi || {
    show_log "$PROJECT_DIR/streamlit.log"
    exit 1
}

# Verification HTTP finale : aucun succes n'est affiche si un service echoue.
curl -fsS http://127.0.0.1:7474 >/dev/null || {
    echo "ERREUR : Neo4j HTTP ne repond pas."
    exit 1
}

curl -fsS http://127.0.0.1:8000/ >/dev/null || {
    echo "ERREUR : FastAPI ne repond pas."
    show_log "$PROJECT_DIR/api.log"
    exit 1
}

# Verifie la chaine complete FastAPI -> Neo4j (connexion et identifiants).
curl -fsS http://127.0.0.1:8000/metiers >/dev/null || {
    echo "ERREUR : FastAPI ne parvient pas a interroger Neo4j"
    echo "(verifiez NEO4J_URI, NEO4J_USER et NEO4J_PASSWORD dans .env)."
    show_log "$PROJECT_DIR/api.log"
    exit 1
}

curl -fsS http://127.0.0.1:8501/_stcore/health >/dev/null || {
    echo "ERREUR : Streamlit ne repond pas."
    show_log "$PROJECT_DIR/streamlit.log"
    exit 1
}

echo ""
echo "======================================"
echo "   PROJET DEMARRE AVEC SUCCES !"
echo "======================================"
echo "Neo4j Browser : http://localhost:7474"
echo "API           : http://127.0.0.1:8000"
echo "Swagger       : http://127.0.0.1:8000/docs"
echo "Streamlit     : http://localhost:8501"
echo "======================================"
