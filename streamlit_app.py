
import logging
import re

import requests
import streamlit as st

# ==========================================
# CONFIGURATION
# ==========================================

API_URL = "http://127.0.0.1:8000"
LOGGER = logging.getLogger(__name__)
SKILL_LEVELS = ["Débutant", "Intermédiaire", "Avancé"]

st.set_page_config(
    page_title="TalentMatch | Recruitment",
    page_icon="TM",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==========================================
# CUSTOM CSS
# ==========================================

st.markdown("""
<style>

.stApp {
    background-color: #F5F7FA;
}

[data-testid="stSidebar"] {
    background-color: #FFFFFF;
    border-right: 1px solid #E5E7EB;
}

.block-container {
    padding-top: 2rem;
    padding-bottom: 3rem;
    max-width: 1450px;
}

h1, h2, h3, h4 {
    color: #253247;
}

div[data-testid="stMetric"] {
    background-color: #FFFFFF;
    padding: 18px;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}

div[data-testid="stExpander"] {
    border: 1px solid #DCE2E8;
    border-radius: 10px;
    background-color: #FFFFFF;
}

.stButton > button {
    border-radius: 8px;
    font-weight: 600;
    min-height: 45px;
}

.st-key-analyser-candidats button[kind="primary"] {
    background-color: #90EE90;
    border-color: #90EE90;
    color: #1F2937;
}

.st-key-analyser-candidats button[kind="primary"]:hover {
    background-color: #7EDC7E;
    border-color: #7EDC7E;
    color: #1F2937;
}

</style>
""", unsafe_allow_html=True)


# ==========================================
# HELPERS
# ==========================================

def get_color(score):

    if score >= 75:
        return "green"

    elif score >= 50:
        return "orange"

    else:
        return "gray"


def fetch_offers():

    try:

        response = requests.get(
            f"{API_URL}/offres",
            timeout=10
        )

        response.raise_for_status()

        return response.json(), None

    except Exception as e:

        return None, str(e)


def fetch_matching(offer_id):

    try:

        response = requests.get(
            f"{API_URL}/matching/{offer_id}",
            timeout=30
        )

        response.raise_for_status()

        return response.json(), None

    except Exception as e:

        return None, str(e)


def api_request(method, path, payload=None, params=None):

    try:
        response = requests.request(
            method,
            f"{API_URL}{path}",
            json=payload,
            params=params,
            timeout=15
        )
    except requests.RequestException:
        LOGGER.exception("API request failed: %s %s", method, path)
        return None, "API indisponible. Vérifiez que le serveur FastAPI fonctionne."

    try:
        response.raise_for_status()
    except requests.HTTPError:
        try:
            response_body = response.json()
        except requests.exceptions.JSONDecodeError:
            response_body = response.text

        detail = (
            response_body.get("detail", response_body)
            if isinstance(response_body, dict)
            else response_body
        )
        if isinstance(detail, list):
            detail = "; ".join(
                item.get("msg", str(item))
                if isinstance(item, dict)
                else str(item)
                for item in detail
            )
        LOGGER.warning(
            "API returned HTTP %s for %s %s: %s",
            response.status_code,
            method,
            path,
            detail
        )
        return None, f"Erreur HTTP {response.status_code} : {detail}"

    if response.status_code == 204:
        return None, None

    try:
        return response.json(), None
    except requests.exceptions.JSONDecodeError:
        LOGGER.exception("API returned invalid JSON for %s %s", method, path)
        return None, "Réponse inattendue du serveur (JSON invalide)."


def display_management_notice(key):

    # The slot always exists (empty or not) so that the widgets below it,
    # notably st.tabs, keep the same position between reruns: otherwise the
    # notice disappearing on the next rerun resets the active tab.
    slot = st.empty()
    notice = st.session_state.pop(key, None)
    if notice:
        slot.success(notice)


def render_skill_editor(
    label,
    available_skills,
    current_skills,
    level_field,
    widget_key,
    disabled=False
):

    current_levels = {
        skill["nom"]: skill.get(level_field)
        for skill in current_skills
        if skill.get("nom")
    }
    skill_options = sorted(
        set(available_skills) | set(current_levels)
    )
    selected_skills = st.multiselect(
        label,
        options=skill_options,
        default=list(current_levels),
        key=f"{widget_key}_selection",
        disabled=disabled
    )

    selected_levels = {}
    if selected_skills:
        columns = st.columns(min(3, len(selected_skills)))
        for index, skill in enumerate(selected_skills):
            current_level = current_levels.get(skill)
            default_index = (
                SKILL_LEVELS.index(current_level)
                if current_level in SKILL_LEVELS
                else 0
            )
            with columns[index % len(columns)]:
                selected_levels[skill] = st.selectbox(
                    f"Niveau de {skill}",
                    SKILL_LEVELS,
                    index=default_index,
                    key=f"{widget_key}_level_{skill}",
                    disabled=disabled
                )

    return [
        {"nom": skill, level_field: selected_levels[skill]}
        for skill in selected_skills
    ]


def format_exerce_score(score):

    if score is None:
        return None
    if isinstance(score, float) and not score.is_integer():
        return f"{score:g}"
    return str(int(score)) if isinstance(score, (int, float)) else str(score)


def format_professions(professions, with_scores=True):

    labels = []
    for profession in professions or []:
        name = profession.get("nom") or profession.get("idMetier") or ""
        score = format_exerce_score(profession.get("score"))
        if with_scores and score is not None:
            name = f"{name} (score EXERCE : {score})"
        if name:
            labels.append(name)
    return ", ".join(labels)


def infer_exerce_score_convention(candidates):

    """Deduce the EXERCE score format from the scores already in Neo4j."""

    scores = [
        profession["score"]
        for candidate in candidates
        for profession in candidate.get("metiers") or []
        if isinstance(profession.get("score"), (int, float))
        and not isinstance(profession.get("score"), bool)
    ]
    if scores and all(isinstance(score, int) for score in scores):
        max_value = 100 if max(scores) <= 100 else None
        return {"integer": True, "max_value": max_value}
    if scores and max(scores) <= 1:
        max_value = 1.0
    elif scores and max(scores) <= 100:
        max_value = 100.0
    else:
        max_value = None
    return {"integer": False, "max_value": max_value}


def render_profession_editor(
    professions,
    current_professions,
    score_convention,
    widget_key,
    disabled=False
):

    """Multiselect of existing Metier nodes + optional EXERCE score each.

    Same convention for the create and update forms. Returns a list of
    {"idMetier", "score"} where score may be None (not provided).
    """

    current_by_id = {
        profession["idMetier"]: profession
        for profession in current_professions or []
        if profession.get("idMetier")
    }
    names_by_id = {
        profession["idMetier"]: profession.get("nom") or profession["idMetier"]
        for profession in professions
    }
    for profession_id, profession in current_by_id.items():
        names_by_id.setdefault(
            profession_id,
            profession.get("nom") or profession_id
        )

    name_counts = {}
    for name in names_by_id.values():
        name_counts[name] = name_counts.get(name, 0) + 1

    def label(profession_id):
        name = names_by_id.get(profession_id, profession_id)
        # Show the id only to disambiguate two professions with the same name.
        return (
            f"{name} ({profession_id})"
            if name_counts.get(name, 0) > 1
            else name
        )

    options = sorted(names_by_id, key=lambda pid: (label(pid).casefold(), pid))
    selected_ids = st.multiselect(
        "Métier(s)",
        options=options,
        default=[pid for pid in current_by_id if pid in names_by_id],
        format_func=label,
        key=f"{widget_key}_professions",
        disabled=disabled,
        placeholder="Sélectionnez un ou plusieurs métiers",
        help=(
            "Métiers exercés par le candidat (relation EXERCE). "
            "Le score EXERCE est facultatif et distinct du score de "
            "correspondance avec une offre."
        )
    )

    integer_scores = score_convention.get("integer", False)
    max_value = score_convention.get("max_value")
    selected = []
    if selected_ids:
        columns = st.columns(min(3, len(selected_ids)))
        for index, profession_id in enumerate(selected_ids):
            current_score = current_by_id.get(profession_id, {}).get("score")
            if isinstance(current_score, (int, float)) and not isinstance(current_score, bool):
                current_score = (
                    int(current_score) if integer_scores else float(current_score)
                )
                if max_value is not None and current_score > max_value:
                    max_value = None
            else:
                current_score = None
            number_kwargs = (
                {"min_value": 0, "step": 1}
                if integer_scores
                else {"min_value": 0.0, "step": 0.01, "format": "%.2f"}
            )
            if max_value is not None:
                number_kwargs["max_value"] = (
                    int(max_value) if integer_scores else float(max_value)
                )
            with columns[index % len(columns)]:
                score = st.number_input(
                    f"Score EXERCE – {label(profession_id)}",
                    value=current_score,
                    placeholder="Non renseigné",
                    key=f"{widget_key}_profession_score_{profession_id}",
                    disabled=disabled,
                    **number_kwargs
                )
            selected.append({"idMetier": profession_id, "score": score})

    return selected


def render_multiline_text(text):

    """Display free text as-is: line breaks and paragraphs kept, no
    Markdown/HTML interpretation of the content."""

    escaped = re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$])", r"\\\1", text)
    paragraphs = re.split(r"\n\s*\n", escaped.replace("\r\n", "\n").strip())
    for paragraph in paragraphs:
        st.markdown(paragraph.replace("\n", "  \n"))


def render_advanced_candidate_search(candidates, skills, professions):

    st.subheader("Recherche avancée")
    skill_tab, profession_tab = st.tabs(
        ["Recherche par compétences", "Recherche par métier"]
    )
    candidates_by_id = {
        candidate.get("idCandidat"): candidate
        for candidate in candidates
        if candidate.get("idCandidat")
    }

    with skill_tab:
        selected_skills = st.multiselect(
            "Compétences requises",
            options=skills,
            key="advanced_skill_search_selection"
        )
        if st.button(
            "Rechercher les candidats",
            key="advanced_skill_search_submit"
        ):
            if not selected_skills:
                st.error("Sélectionnez au moins une compétence.")
            else:
                result, error = api_request(
                    "GET",
                    "/candidats/recherche",
                    params=[("competences", skill) for skill in selected_skills]
                )
                if error:
                    st.session_state.pop("advanced_skill_search_result", None)
                    st.error(error)
                elif (
                    not isinstance(result, dict)
                    or not isinstance(result.get("candidats"), list)
                ):
                    st.session_state.pop("advanced_skill_search_result", None)
                    st.error("Réponse inattendue de l’API de recherche.")
                else:
                    st.session_state["advanced_skill_search_result"] = result

        skill_result = st.session_state.get("advanced_skill_search_result")
        if skill_result:
            results = skill_result["candidats"]
            st.metric("Candidats trouvés", skill_result.get("nombreCandidats", len(results)))
            if not results:
                st.info("Aucun candidat ne possède toutes les compétences sélectionnées.")
            else:
                st.dataframe(
                    [
                        {
                            "Identifiant": result.get("id", ""),
                            "Nom": result.get("nom", ""),
                            "Prénom": result.get("prenom", ""),
                            "Ville": result.get("ville", ""),
                            "Expérience (années)": result.get("experience", 0),
                            "Niveau d’études": result.get("niveauEtude", "")
                        }
                        for result in results
                    ],
                    hide_index=True,
                    width="stretch"
                )
                for result in results:
                    candidate_id = result.get("id")
                    full_candidate = candidates_by_id.get(candidate_id, result)
                    with st.expander(
                        f'{result.get("prenom", "")} {result.get("nom", "")} '
                        f'({candidate_id})'
                    ):
                        st.write(f'**Email :** {full_candidate.get("email", "Non renseigné")}')
                        st.write(f'**Ville :** {full_candidate.get("ville", "Non renseignée")}')
                        st.write(
                            f'**Expérience :** '
                            f'{full_candidate.get("anneesExperience", result.get("experience", 0))} an(s)'
                        )
                        st.write(
                            f'**Niveau d’études :** '
                            f'{full_candidate.get("niveauEtude", result.get("niveauEtude", "Non renseigné"))}'
                        )
                        st.markdown("**Compétences correspondant à la recherche**")
                        st.dataframe(
                            result.get("competencesTrouvees", []),
                            hide_index=True,
                            width="stretch"
                        )
                        st.markdown("**Profil complet : compétences**")
                        st.dataframe(
                            full_candidate.get("competences") or [],
                            hide_index=True,
                            width="stretch"
                        )

    with profession_tab:
        profession_options = {
            f'{profession["nom"]} ({profession["idMetier"]})':
                profession["nom"]
            for profession in professions
        }
        if not profession_options:
            st.info("Aucun métier disponible pour effectuer une recherche.")
            return

        selected_profession = st.selectbox(
            "Métier recherché",
            list(profession_options),
            key="advanced_profession_search_selection"
        )
        if st.button(
            "Rechercher par métier",
            key="advanced_profession_search_submit"
        ):
            result, error = api_request(
                "GET",
                "/candidats/metier",
                params={"metier": profession_options[selected_profession]}
            )
            if error:
                st.session_state.pop("advanced_profession_search_result", None)
                st.error(error)
            elif (
                not isinstance(result, dict)
                or not isinstance(result.get("candidats"), list)
            ):
                st.session_state.pop("advanced_profession_search_result", None)
                st.error("Réponse inattendue de l’API de recherche par métier.")
            else:
                st.session_state["advanced_profession_search_result"] = result

        profession_result = st.session_state.get(
            "advanced_profession_search_result"
        )
        if profession_result:
            results = profession_result["candidats"]
            st.metric(
                "Candidats trouvés",
                profession_result.get("nombreCandidats", len(results))
            )
            if not results:
                st.info("Aucun candidat n’est associé à ce métier.")
            else:
                st.dataframe(
                    [
                        {
                            "Identifiant": result.get("id", ""),
                            "Nom": result.get("nom", ""),
                            "Prénom": result.get("prenom", ""),
                            "Ville": result.get("ville", ""),
                            "Métier": result.get("metier", ""),
                            "Score EXERCE": result.get("score")
                        }
                        for result in results
                    ],
                    hide_index=True,
                    width="stretch"
                )
                for result in results:
                    candidate_id = result.get("id")
                    full_candidate = candidates_by_id.get(candidate_id, result)
                    score = result.get("score")
                    score_label = (
                        f" | score EXERCE {score}"
                        if score is not None
                        else ""
                    )
                    with st.expander(
                        f'{result.get("prenom", "")} {result.get("nom", "")} '
                        f'({candidate_id}){score_label}'
                    ):
                        st.write(f'**Email :** {full_candidate.get("email", "Non renseigné")}')
                        st.write(f'**Ville :** {result.get("ville", "Non renseignée")}')
                        st.write(
                            f'**Expérience :** '
                            f'{result.get("experience", 0)} an(s)'
                        )
                        st.write(
                            f'**Niveau d’études :** '
                            f'{result.get("niveauEtude", "Non renseigné")}'
                        )
                        st.write(f'**Métier exercé :** {result.get("metier", "")}')
                        if score is not None:
                            st.write(f"**Score EXERCE :** {score}")


def render_metric(label, value):

    st.metric(
        label=label,
        value=value
    )


def render_skill_list(skills, status):

    if not skills:
        st.caption("Aucune")
        return

    for skill in skills:

        if status == "good":

            st.markdown(f"- :green[{skill}]")

        elif status == "weak":

            st.markdown(f"- :orange[{skill}]")

        elif status == "missing":

            st.markdown(f"- :red[{skill}]")


# ==========================================
# CANDIDATE CARD
# ==========================================

def render_candidate_card(candidate, rank):

    score = candidate.get("score", 0)

    experience = candidate.get("experience", 0)

    education = candidate.get(
        "niveauEtude",
        "Non renseigné"
    )

    city = candidate.get(
        "ville",
        "Non renseignée"
    )

    name = (
        f'{candidate.get("prenom", "")} '
        f'{candidate.get("nom", "")}'
    )

    candidate_id = candidate.get("id", "")

    with st.container(border=True):

        col1, col2 = st.columns(
            [4, 1]
        )

        with col1:

            st.markdown(
                f"### {rank}. {name}"
            )

            st.caption(candidate_id)

            st.write(
                f"{city} | {experience} année(s) "
                f"d'expérience | {education}"
            )

            # Professions exercised by the candidate (EXERCE), distinct
            # from the offer's profession and from the matching score.
            if "metiers" in candidate:
                professions_label = (
                    format_professions(
                        candidate.get("metiers"),
                        with_scores=False
                    )
                    or "Aucun métier associé"
                )
            else:
                professions_label = (
                    "Information non fournie par l'API "
                    "(relancez l'analyse)"
                )
            st.markdown(
                f"**Métier(s) exercé(s) :** {professions_label}"
            )

        with col2:

            st.metric(
                "Correspondance",
                f"{score:.2f}%"
            )

        st.progress(
            int(max(0, min(score, 100))),
            text="Score de correspondance avec l'offre"
        )


# ==========================================
# CANDIDATE PROFILE
# ==========================================

def render_profile(candidate, offer):

    details = candidate.get("details", [])

    satisfied = candidate.get(
        "competencesSatisfaites",
        []
    )

    missing = candidate.get(
        "competencesManquantes",
        []
    )

    insufficient = candidate.get(
        "competencesNiveauInsuffisant",
        []
    )


    # ======================================
    # GENERAL INFORMATION
    # ======================================

    st.markdown("### Informations générales")

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "Ville",
            candidate.get(
                "ville",
                "Non renseignée"
            )
        )

    with col2:

        st.metric(
            "Expérience",
            f'{candidate.get("experience", 0)} année(s)'
        )

    with col3:

        st.metric(
            "Formation",
            candidate.get(
                "niveauEtude",
                "Non renseigné"
            )
        )


    # ======================================
    # PROFESSIONS (EXERCE)
    # ======================================

    with st.container(border=True):

        st.markdown("#### Métiers exercés")

        candidate_professions = candidate.get("metiers") or []

        if candidate_professions:

            st.dataframe(
                [
                    {
                        "Métier": profession.get("nom", ""),
                        "Score EXERCE": format_exerce_score(
                            profession.get("score")
                        ) or "Non renseigné"
                    }
                    for profession in candidate_professions
                ],
                hide_index=True,
                width="stretch"
            )

            st.caption(
                "Le score EXERCE caractérise la relation entre le "
                "candidat et le métier. Il est indépendant du score "
                "de correspondance avec l'offre."
            )

        else:

            st.caption("Aucun métier associé.")


    st.divider()


    # ======================================
    # SKILL SUMMARY
    # ======================================

    st.markdown("### Évaluation des compétences")

    col1, col2, col3 = st.columns(3)

    with col1:

        st.metric(
            "Compétences satisfaites",
            len(satisfied)
        )

    with col2:

        st.metric(
            "Compétences manquantes",
            len(missing)
        )

    with col3:

        st.metric(
            "À renforcer",
            len(insufficient)
        )


    # ======================================
    # SKILL CATEGORIES
    # ======================================

    col1, col2 = st.columns(2)

    with col1:

        with st.container(border=True):

            st.markdown(
                "#### Compétences maîtrisées"
            )

            render_skill_list(
                satisfied,
                "good"
            )

    with col2:

        with st.container(border=True):

            st.markdown(
                "#### Compétences à renforcer"
            )

            render_skill_list(
                insufficient,
                "weak"
            )


    with st.container(border=True):

        st.markdown(
            "#### Compétences absentes"
        )

        render_skill_list(
            missing,
            "missing"
        )


    st.divider()


    # ======================================
    # DETAILED SKILL COMPARISON
    # ======================================

    st.markdown(
        "### Comparaison avec les exigences de l'offre"
    )

    for detail in details:

        competence = detail.get(
            "competence",
            ""
        )

        niveau_requis = detail.get(
            "niveauRequis",
            ""
        )

        niveau_candidat = detail.get(
            "niveauCandidat"
        )

        satisfaction = detail.get(
            "satisfaction",
            0
        )


        if niveau_candidat is None:

            status = "Compétence absente"

        elif satisfaction >= 100:

            status = "Niveau atteint"

        elif satisfaction > 0:

            status = "Niveau à renforcer"

        else:

            status = "Niveau insuffisant"


        with st.container(border=True):

            col1, col2 = st.columns(
                [2, 1]
            )

            with col1:

                st.markdown(
                    f"**{competence}**"
                )

                st.caption(
                    f"Niveau requis : {niveau_requis}"
                )

                st.caption(
                    f"Niveau du candidat : "
                    f"{niveau_candidat or 'Non renseigné'}"
                )

            with col2:

                st.write(status)

                st.progress(
                    int(
                        max(
                            0,
                            min(
                                satisfaction,
                                100
                            )
                        )
                    )
                )


    st.divider()

    st.caption(
        "L'évaluation repose sur les compétences requises "
        "par l'offre et les niveaux de maîtrise déclarés "
        "dans le profil du candidat."
    )


def render_candidate_management():

    st.title("Gestion des candidats")
    st.caption("Consultez et gérez les profils enregistrés.")
    display_management_notice("candidate_management_notice")

    response, error = api_request("GET", "/candidats")
    if error:
        st.error(error)
        return
    if (
        not isinstance(response, dict)
        or not isinstance(response.get("candidats"), list)
    ):
        st.error("Réponse inattendue de l’API pour la liste des candidats.")
        return

    candidates = response["candidats"]
    skills, skills_error = api_request("GET", "/competences")
    if not isinstance(skills, list) or any(
        not isinstance(skill, str) for skill in skills
    ):
        skills_error = skills_error or "Réponse inattendue pour les compétences."
        skills = []
    professions, professions_error = api_request("GET", "/metiers")
    if not isinstance(professions, list) or any(
        not isinstance(profession, dict)
        or not profession.get("idMetier")
        or not profession.get("nom")
        for profession in professions
    ):
        professions_error = professions_error or "Réponse inattendue pour les métiers."
        professions = []
    exerce_score_convention = infer_exerce_score_convention(candidates)

    read_tab, create_tab, update_tab, delete_tab, advanced_tab = st.tabs(
        ["Consulter", "Ajouter", "Modifier", "Supprimer", "Recherche avancée"]
    )

    with read_tab:
        st.metric("Nombre total de candidats", len(candidates))
        search_col, city_col, education_col = st.columns(3)
        with search_col:
            search = st.text_input(
                "Rechercher par nom ou prénom",
                key="candidate_read_search"
            ).strip().casefold()
        with city_col:
            cities = sorted({
                candidate.get("ville", "")
                for candidate in candidates
                if candidate.get("ville")
            })
            selected_city = st.selectbox(
                "Filtrer par ville",
                ["Toutes"] + cities,
                key="candidate_read_city"
            )
        with education_col:
            educations = sorted({
                candidate.get("niveauEtude", "")
                for candidate in candidates
                if candidate.get("niveauEtude")
            })
            selected_education = st.selectbox(
                "Filtrer par niveau d’études",
                ["Tous"] + educations,
                key="candidate_read_education"
            )

        filtered_candidates = [
            candidate for candidate in candidates
            if (
                not search
                or search in candidate.get("nom", "").casefold()
                or search in candidate.get("prenom", "").casefold()
            )
            and (
                selected_city == "Toutes"
                or candidate.get("ville") == selected_city
            )
            and (
                selected_education == "Tous"
                or candidate.get("niveauEtude") == selected_education
            )
        ]
        st.caption(
            f"{len(filtered_candidates)} candidat(s) affiché(s)"
        )
        st.dataframe(
            [
                {
                    "Identifiant": candidate.get("idCandidat", ""),
                    "Nom": candidate.get("nom", ""),
                    "Prénom": candidate.get("prenom", ""),
                    "Email": candidate.get("email", ""),
                    "Ville": candidate.get("ville", ""),
                    "Expérience (années)": candidate.get(
                        "anneesExperience", 0
                    ),
                    "Niveau d’études": candidate.get("niveauEtude", ""),
                    "Compétences": len(candidate.get("competences") or []),
                    "Métier(s)": ", ".join(
                        profession.get("nom", "")
                        for profession in candidate.get("metiers", [])
                        if profession.get("nom")
                    ) or "Aucun métier associé"
                }
                for candidate in filtered_candidates
            ],
            hide_index=True,
            width="stretch"
        )
        if filtered_candidates:
            candidate_by_id = {
                candidate["idCandidat"]: candidate
                for candidate in filtered_candidates
            }
            selected_id = st.selectbox(
                "Consulter un profil complet",
                list(candidate_by_id),
                format_func=lambda candidate_id: (
                    f'{candidate_by_id[candidate_id].get("prenom", "")} '
                    f'{candidate_by_id[candidate_id].get("nom", "")} '
                    f'({candidate_id})'
                ),
                key="candidate_profile_id"
            )
            profile = candidate_by_id[selected_id]
            with st.expander("Détails du profil", expanded=True):
                first_col, second_col = st.columns(2)
                with first_col:
                    st.write(f'**Identifiant :** {profile.get("idCandidat", "")}')
                    st.write(f'**Nom :** {profile.get("nom", "")}')
                    st.write(f'**Prénom :** {profile.get("prenom", "")}')
                    st.write(f'**Email :** {profile.get("email", "")}')
                with second_col:
                    st.write(f'**Ville :** {profile.get("ville", "")}')
                    st.write(
                        f'**Expérience :** '
                        f'{profile.get("anneesExperience", 0)} an(s)'
                    )
                    st.write(
                        f'**Niveau d’études :** '
                        f'{profile.get("niveauEtude", "")}'
                    )
                st.markdown("#### Compétences")
                st.dataframe(
                    profile.get("competences") or [],
                    hide_index=True,
                    width="stretch"
                )
                st.markdown("#### Métiers exercés")
                candidate_professions = profile.get("metiers") or []
                if candidate_professions:
                    st.dataframe(
                        [
                            {
                                "Métier": profession.get("nom", ""),
                                "Score EXERCE": profession.get("score")
                            }
                            for profession in candidate_professions
                        ],
                        hide_index=True,
                        width="stretch"
                    )
                else:
                    st.caption("Aucun métier associé.")
        elif candidates:
            st.info("Aucun candidat ne correspond à ces filtres.")
        else:
            st.info("Aucun candidat n’est enregistré pour le moment.")

    with advanced_tab:
        if professions_error:
            st.error(f"Impossible de charger les métiers : {professions_error}")
        render_advanced_candidate_search(
            candidates,
            skills,
            professions
        )

    with create_tab:
        st.subheader("Ajouter un candidat")
        if skills_error:
            st.error(f"Impossible de charger les compétences : {skills_error}")
        candidate_skills = render_skill_editor(
            "Compétences",
            skills,
            [],
            "niveau",
            "candidate_create",
            disabled=bool(skills_error)
        )
        if professions_error:
            st.error(f"Impossible de charger les métiers : {professions_error}")
        elif not professions:
            st.info("Aucun métier n’est disponible dans Neo4j.")
        candidate_professions = render_profession_editor(
            professions,
            [],
            exerce_score_convention,
            "candidate_create",
            disabled=bool(professions_error) or not professions
        )
        with st.form("candidate_create_form"):
            first_col, second_col = st.columns(2)
            with first_col:
                candidate_id = st.text_input("Identifiant", key="candidate_create_id")
                last_name = st.text_input("Nom", key="candidate_create_last_name")
                email = st.text_input("Email", key="candidate_create_email")
                experience = st.number_input(
                    "Années d’expérience",
                    min_value=0,
                    step=1,
                    key="candidate_create_experience"
                )
            with second_col:
                first_name = st.text_input("Prénom", key="candidate_create_first_name")
                city = st.text_input("Ville", key="candidate_create_city")
                education = st.text_input(
                    "Niveau d’études",
                    key="candidate_create_education"
                )
            submitted = st.form_submit_button(
                "Créer le candidat",
                type="primary",
                disabled=bool(skills_error)
            )

        if submitted:
            required_values = {
                "Identifiant": candidate_id,
                "Nom": last_name,
                "Prénom": first_name,
                "Email": email,
                "Ville": city,
                "Niveau d’études": education
            }
            missing = [
                field for field, value in required_values.items()
                if not value.strip()
            ]
            if missing:
                st.error(f"Champs obligatoires : {', '.join(missing)}.")
            elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
                st.error("L’adresse email n’a pas un format valide.")
            else:
                payload = {
                    "idCandidat": candidate_id.strip(),
                    "nom": last_name.strip(),
                    "prenom": first_name.strip(),
                    "email": email.strip(),
                    "ville": city.strip(),
                    "anneesExperience": int(experience),
                    "niveauEtude": education.strip(),
                    "competences": candidate_skills,
                    "metiers": candidate_professions
                }
                _, request_error = api_request(
                    "POST", "/candidats", payload
                )
                if request_error:
                    st.error(request_error)
                else:
                    st.session_state["candidate_management_notice"] = (
                        f"Candidat {payload['idCandidat']} créé avec succès."
                    )
                    st.rerun()

    with update_tab:
        st.subheader("Modifier un candidat")
        if not candidates:
            st.info("Ajoutez d’abord un candidat pour pouvoir le modifier.")
        else:
            candidate_by_id = {
                candidate["idCandidat"]: candidate
                for candidate in candidates
            }
            selected_id = st.selectbox(
                "Candidat à modifier",
                list(candidate_by_id),
                format_func=lambda candidate_id: (
                    f'{candidate_by_id[candidate_id].get("prenom", "")} '
                    f'{candidate_by_id[candidate_id].get("nom", "")} '
                    f'({candidate_id})'
                ),
                key="candidate_update_id"
            )
            current_candidate = candidate_by_id[selected_id]
            if skills_error:
                st.error(f"Impossible de charger les compétences : {skills_error}")
            candidate_skills = render_skill_editor(
                "Compétences et niveaux",
                skills,
                current_candidate.get("competences") or [],
                "niveau",
                f"candidate_update_{selected_id}",
                disabled=bool(skills_error)
            )
            if professions_error:
                st.error(
                    f"Impossible de charger les métiers : {professions_error}. "
                    "Les métiers actuels du candidat seront conservés."
                )
            candidate_professions = render_profession_editor(
                professions,
                current_candidate.get("metiers") or [],
                exerce_score_convention,
                f"candidate_update_{selected_id}",
                disabled=bool(professions_error)
            )
            with st.form(f"candidate_update_form_{selected_id}"):
                first_col, second_col = st.columns(2)
                with first_col:
                    last_name = st.text_input(
                        "Nom",
                        value=current_candidate.get("nom", ""),
                        key=f"candidate_update_last_name_{selected_id}"
                    )
                    email = st.text_input(
                        "Email",
                        value=current_candidate.get("email", ""),
                        key=f"candidate_update_email_{selected_id}"
                    )
                    experience = st.number_input(
                        "Années d’expérience",
                        min_value=0,
                        value=max(0, int(current_candidate.get("anneesExperience") or 0)),
                        step=1,
                        key=f"candidate_update_experience_{selected_id}"
                    )
                with second_col:
                    first_name = st.text_input(
                        "Prénom",
                        value=current_candidate.get("prenom", ""),
                        key=f"candidate_update_first_name_{selected_id}"
                    )
                    city = st.text_input(
                        "Ville",
                        value=current_candidate.get("ville", ""),
                        key=f"candidate_update_city_{selected_id}"
                    )
                    education = st.text_input(
                        "Niveau d’études",
                        value=current_candidate.get("niveauEtude", ""),
                        key=f"candidate_update_education_{selected_id}"
                    )
                submitted = st.form_submit_button(
                    "Enregistrer les modifications",
                    type="primary",
                    disabled=bool(skills_error)
                )
            if submitted:
                required_values = {
                    "Nom": last_name,
                    "Prénom": first_name,
                    "Email": email,
                    "Ville": city,
                    "Niveau d’études": education
                }
                missing = [
                    field for field, value in required_values.items()
                    if not value.strip()
                ]
                if missing:
                    st.error(f"Champs obligatoires : {', '.join(missing)}.")
                elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
                    st.error("L’adresse email n’a pas un format valide.")
                else:
                    payload = {
                        "idCandidat": selected_id,
                        "nom": last_name.strip(),
                        "prenom": first_name.strip(),
                        "email": email.strip(),
                        "ville": city.strip(),
                        "anneesExperience": int(experience),
                        "niveauEtude": education.strip(),
                        "competences": candidate_skills
                    }
                    # Professions are only sent when the list could be
                    # loaded: otherwise the existing EXERCE relationships
                    # are left untouched by the API.
                    if not professions_error:
                        payload["metiers"] = candidate_professions
                    _, request_error = api_request(
                        "PUT",
                        f"/candidats/{selected_id}",
                        payload
                    )
                    if request_error:
                        st.error(request_error)
                    else:
                        st.session_state["candidate_management_notice"] = (
                            f"Candidat {selected_id} modifié avec succès."
                        )
                        st.rerun()

    with delete_tab:
        st.subheader("Supprimer un candidat")
        if not candidates:
            st.info("Aucun candidat à supprimer.")
        else:
            candidate_by_id = {
                candidate["idCandidat"]: candidate
                for candidate in candidates
            }
            selected_id = st.selectbox(
                "Candidat à supprimer",
                list(candidate_by_id),
                format_func=lambda candidate_id: (
                    f'{candidate_by_id[candidate_id].get("prenom", "")} '
                    f'{candidate_by_id[candidate_id].get("nom", "")} '
                    f'({candidate_id})'
                ),
                key="candidate_delete_id"
            )
            selected_candidate = candidate_by_id[selected_id]
            st.warning(
                f"Vous allez supprimer "
                f"{selected_candidate.get('prenom', '')} "
                f"{selected_candidate.get('nom', '')} ({selected_id})."
            )
            with st.form("candidate_delete_form"):
                confirmed = st.checkbox(
                    "Je confirme la suppression définitive."
                )
                submitted = st.form_submit_button(
                    "Supprimer le candidat",
                    type="primary"
                )
            if submitted:
                if not confirmed:
                    st.error("Confirmez la suppression avant de continuer.")
                else:
                    _, request_error = api_request(
                        "DELETE", f"/candidats/{selected_id}"
                    )
                    if request_error:
                        st.error(request_error)
                    else:
                        st.session_state["candidate_management_notice"] = (
                            f"Candidat {selected_id} supprimé."
                        )
                        st.rerun()


def render_offer_management():

    st.title("Gestion des offres")
    st.caption("Consultez et gérez les offres d’emploi enregistrées.")
    display_management_notice("offer_management_notice")

    offers, error = api_request("GET", "/offres")
    if error:
        st.error(error)
        return
    if not isinstance(offers, list):
        st.error("Réponse inattendue de l’API pour la liste des offres.")
        return

    skills, skills_error = api_request("GET", "/competences")
    if not isinstance(skills, list) or any(
        not isinstance(skill, str) for skill in skills
    ):
        skills_error = skills_error or "Réponse inattendue pour les compétences."
        skills = []
    professions, professions_error = api_request("GET", "/metiers")
    if not isinstance(professions, list) or any(
        not isinstance(profession, dict)
        or not profession.get("idMetier")
        or not profession.get("nom")
        for profession in professions
    ):
        professions_error = professions_error or "Réponse inattendue pour les métiers."
        professions = []

    read_tab, create_tab, update_tab, delete_tab = st.tabs(
        ["Consulter", "Ajouter", "Modifier", "Supprimer"]
    )

    with read_tab:
        st.metric("Nombre total d’offres", len(offers))
        search = st.text_input(
            "Rechercher par titre ou entreprise",
            key="offer_read_search"
        ).strip().casefold()
        filtered_offers = [
            offer for offer in offers
            if (
                not search
                or search in offer.get("titre", "").casefold()
                or search in offer.get("entreprise", "").casefold()
            )
        ]
        st.caption(f"{len(filtered_offers)} offre(s) affichée(s)")
        st.dataframe(
            [
                {
                    "Identifiant": offer.get("id", ""),
                    "Titre": offer.get("titre", ""),
                    "Entreprise": offer.get("entreprise", ""),
                    "Ville": offer.get("ville", ""),
                    "Contrat": offer.get("typeContrat", ""),
                    "Métier": offer.get("metier", ""),
                    "Compétences requises": len(
                        offer.get("competences") or []
                    )
                }
                for offer in filtered_offers
            ],
            hide_index=True,
            width="stretch"
        )
        if filtered_offers:
            offers_by_id = {offer["id"]: offer for offer in filtered_offers}
            selected_id = st.selectbox(
                "Consulter les détails d’une offre",
                list(offers_by_id),
                format_func=lambda offer_id: (
                    f'{offers_by_id[offer_id].get("titre", "")} '
                    f'({offer_id})'
                ),
                key="offer_details_id"
            )
            selected_offer = offers_by_id[selected_id]
            with st.expander("Détails de l’offre", expanded=True):
                st.write(f'**Entreprise :** {selected_offer.get("entreprise", "")}')
                st.write(f'**Ville :** {selected_offer.get("ville", "")}')
                st.write(f'**Contrat :** {selected_offer.get("typeContrat", "")}')
                st.write(f'**Métier :** {selected_offer.get("metier", "")}')
                st.markdown("#### Description du poste")
                offer_description = selected_offer.get("description")
                if isinstance(offer_description, str) and offer_description.strip():
                    with st.container(border=True):
                        render_multiline_text(offer_description)
                else:
                    st.caption("Aucune description renseignée pour cette offre.")
                st.markdown("#### Compétences requises")
                st.dataframe(
                    selected_offer.get("competences") or [],
                    hide_index=True,
                    width="stretch"
                )
        elif offers:
            st.info("Aucune offre ne correspond à cette recherche.")
        else:
            st.info("Aucune offre n’est enregistrée pour le moment.")

    with create_tab:
        st.subheader("Ajouter une offre")
        if skills_error:
            st.error(f"Impossible de charger les compétences : {skills_error}")
        if professions_error:
            st.error(f"Impossible de charger les métiers : {professions_error}")
        offer_skills = render_skill_editor(
            "Compétences requises",
            skills,
            [],
            "niveauRequis",
            "offer_create",
            disabled=bool(skills_error)
        )
        profession_labels = {
            f'{profession["nom"]} ({profession["idMetier"]})':
                profession["idMetier"]
            for profession in professions
        }
        with st.form("offer_create_form"):
            offer_id = st.text_input("Identifiant de l’offre", key="offer_create_id")
            title = st.text_input("Titre", key="offer_create_title")
            company = st.text_input("Entreprise", key="offer_create_company")
            city = st.text_input("Ville", key="offer_create_city")
            contract_type = st.text_input(
                "Type de contrat",
                key="offer_create_contract_type"
            )
            description = st.text_area(
                "Description",
                key="offer_create_description"
            )
            if profession_labels:
                selected_profession_label = st.selectbox(
                    "Métier",
                    list(profession_labels),
                    key="offer_create_profession"
                )
            else:
                selected_profession_label = None
                st.info("Aucun métier disponible via l’API.")
            submitted = st.form_submit_button(
                "Créer l’offre",
                type="primary",
                disabled=bool(skills_error or professions_error or not profession_labels)
            )
        if submitted:
            required_values = {
                "Identifiant": offer_id,
                "Titre": title,
                "Entreprise": company,
                "Ville": city,
                "Type de contrat": contract_type,
                "Description": description
            }
            missing = [
                field for field, value in required_values.items()
                if not value.strip()
            ]
            if missing:
                st.error(f"Champs obligatoires : {', '.join(missing)}.")
            else:
                payload = {
                    "idOffre": offer_id.strip(),
                    "titre": title.strip(),
                    "entreprise": company.strip(),
                    "ville": city.strip(),
                    "typeContrat": contract_type.strip(),
                    "description": description.strip(),
                    "idMetier": profession_labels[selected_profession_label],
                    "competences": offer_skills
                }
                _, request_error = api_request("POST", "/offres", payload)
                if request_error:
                    st.error(request_error)
                else:
                    st.session_state["offer_management_notice"] = (
                        f"Offre {payload['idOffre']} créée avec succès."
                    )
                    st.rerun()

    with update_tab:
        st.subheader("Modifier une offre")
        if not offers:
            st.info("Ajoutez d’abord une offre pour pouvoir la modifier.")
        else:
            offers_by_id = {offer["id"]: offer for offer in offers}
            selected_id = st.selectbox(
                "Offre à modifier",
                list(offers_by_id),
                format_func=lambda offer_id: (
                    f'{offers_by_id[offer_id].get("titre", "")} '
                    f'({offer_id})'
                ),
                key="offer_update_id"
            )
            current_offer = offers_by_id[selected_id]
            if skills_error:
                st.error(f"Impossible de charger les compétences : {skills_error}")
            if professions_error:
                st.error(f"Impossible de charger les métiers : {professions_error}")
            offer_skills = render_skill_editor(
                "Compétences requises et niveaux",
                skills,
                current_offer.get("competences") or [],
                "niveauRequis",
                f"offer_update_{selected_id}",
                disabled=bool(skills_error)
            )
            profession_labels = {
                f'{profession["nom"]} ({profession["idMetier"]})':
                    profession["idMetier"]
                for profession in professions
            }
            current_profession_id = current_offer.get("idMetier")
            profession_label_by_id = {
                profession["idMetier"]:
                    f'{profession["nom"]} ({profession["idMetier"]})'
                for profession in professions
            }
            current_profession_label = profession_label_by_id.get(
                current_profession_id
            )
            if not current_profession_label and current_offer.get("metier"):
                current_profession_label = next(
                    (
                        label for label in profession_labels
                        if label.startswith(current_offer["metier"] + " (")
                    ),
                    None
                )
            if current_profession_label is None and profession_labels:
                current_profession_label = next(iter(profession_labels))
            if not current_offer.get("competences") and "competences" not in current_offer:
                st.warning(
                    "Les détails des compétences ne sont pas fournis par "
                    "l’API active. Redémarrez FastAPI pour les charger."
                )
            if not current_offer.get("idMetier") and not current_profession_label:
                st.warning(
                    "L’identifiant du métier n’est pas fourni par l’API active. "
                    "Redémarrez FastAPI pour modifier cette offre."
                )
            with st.form(f"offer_update_form_{selected_id}"):
                title = st.text_input(
                    "Titre",
                    value=current_offer.get("titre", ""),
                    key=f"offer_update_title_{selected_id}"
                )
                company = st.text_input(
                    "Entreprise",
                    value=current_offer.get("entreprise", ""),
                    key=f"offer_update_company_{selected_id}"
                )
                city = st.text_input(
                    "Ville",
                    value=current_offer.get("ville", ""),
                    key=f"offer_update_city_{selected_id}"
                )
                contract_type = st.text_input(
                    "Type de contrat",
                    value=current_offer.get("typeContrat", ""),
                    key=f"offer_update_contract_type_{selected_id}"
                )
                description = st.text_area(
                    "Description",
                    value=current_offer.get("description", ""),
                    key=f"offer_update_description_{selected_id}"
                )
                if profession_labels:
                    selected_profession_label = st.selectbox(
                        "Métier",
                        list(profession_labels),
                        index=(
                            list(profession_labels).index(current_profession_label)
                            if current_profession_label in profession_labels
                            else 0
                        ),
                        key=f"offer_update_profession_{selected_id}"
                    )
                else:
                    selected_profession_label = None
                submitted = st.form_submit_button(
                    "Enregistrer les modifications",
                    type="primary",
                    disabled=bool(skills_error or professions_error or not profession_labels)
                )
            if submitted:
                required_values = {
                    "Titre": title,
                    "Entreprise": company,
                    "Ville": city,
                    "Type de contrat": contract_type,
                    "Description": description
                }
                missing = [
                    field for field, value in required_values.items()
                    if not value.strip()
                ]
                if missing:
                    st.error(f"Champs obligatoires : {', '.join(missing)}.")
                elif selected_profession_label is None:
                    st.error("Sélectionnez un métier.")
                else:
                    payload = {
                        "idOffre": selected_id,
                        "titre": title.strip(),
                        "entreprise": company.strip(),
                        "ville": city.strip(),
                        "typeContrat": contract_type.strip(),
                        "description": description.strip(),
                        "idMetier": profession_labels[selected_profession_label],
                        "competences": offer_skills
                    }
                    _, request_error = api_request(
                        "PUT",
                        f"/offres/{selected_id}",
                        payload
                    )
                    if request_error:
                        st.error(request_error)
                    else:
                        st.session_state["offer_management_notice"] = (
                            f"Offre {selected_id} modifiée avec succès."
                        )
                        st.rerun()

    with delete_tab:
        st.subheader("Supprimer une offre")
        if not offers:
            st.info("Aucune offre à supprimer.")
        else:
            offers_by_id = {offer["id"]: offer for offer in offers}
            selected_id = st.selectbox(
                "Offre à supprimer",
                list(offers_by_id),
                format_func=lambda offer_id: (
                    f'{offers_by_id[offer_id].get("titre", "")} '
                    f'({offer_id})'
                ),
                key="offer_delete_id"
            )
            selected_offer = offers_by_id[selected_id]
            st.warning(
                f"Vous allez supprimer l’offre "
                f"« {selected_offer.get('titre', '')} » de "
                f"{selected_offer.get('entreprise', '')} ({selected_id})."
            )
            with st.form("offer_delete_form"):
                confirmed = st.checkbox(
                    "Je confirme la suppression définitive."
                )
                submitted = st.form_submit_button(
                    "Supprimer l’offre",
                    type="primary"
                )
            if submitted:
                if not confirmed:
                    st.error("Confirmez la suppression avant de continuer.")
                else:
                    _, request_error = api_request(
                        "DELETE", f"/offres/{selected_id}"
                    )
                    if request_error:
                        st.error(request_error)
                    else:
                        st.session_state["offer_management_notice"] = (
                            f"Offre {selected_id} supprimée."
                        )
                        st.rerun()


# ==========================================
# SIDEBAR
# ==========================================

with st.sidebar:

    st.markdown(
        "# TalentMatch"
    )

    st.caption(
        "Recruitment platform"
    )

    st.divider()

    st.markdown("### Workspace")
    selected_workspace = st.radio(
        "Navigation",
        [
            "Matching des candidats",
            "Gestion des candidats",
            "Gestion des offres"
        ],
        label_visibility="collapsed"
    )

    st.divider()

    st.markdown(
        "### À propos"
    )

    st.write(
        "Plateforme de correspondance entre candidats "
        "et offres d'emploi basée sur les compétences."
    )

    st.divider()

    st.caption(
        "Neo4j | FastAPI | Streamlit"
    )


# ==========================================
# WORKSPACE NAVIGATION
# ==========================================

if selected_workspace == "Gestion des candidats":
    render_candidate_management()
    st.stop()
elif selected_workspace == "Gestion des offres":
    # Own container: its tabs are not at the same position as the candidate
    # tabs, so the active tab (e.g. "Supprimer") is not carried over from
    # one workspace to the other.
    with st.container():
        render_offer_management()
    st.stop()


# ==========================================
# MAIN HEADER
# ==========================================

st.title(
    "Candidate Matching"
)

st.write(
    "Analysez les profils et identifiez les candidats "
    "les plus adaptés à vos offres d'emploi."
)

st.divider()


# ==========================================
# LOAD OFFERS
# ==========================================

offres, error = fetch_offers()

if error:

    st.error(
        "Impossible de communiquer avec le serveur. "
        "Vérifiez que FastAPI est en cours d'exécution."
    )

    st.code(error)

    st.stop()


if not offres:

    st.warning(
        "Aucune offre disponible."
    )

    st.stop()


# ==========================================
# OFFER SELECTION
# ==========================================

st.markdown(
    "### Sélection de l'offre"
)

options = {

    f'{offre["id"]} | {offre["titre"]} | '
    f'{offre.get("entreprise", "")}':
    offre["id"]

    for offre in offres

}

selected_label = st.selectbox(
    "Choisissez une offre d'emploi",
    options=list(options.keys())
)

selected_id = options[selected_label]

selected_offer = next(

    offre for offre in offres

    if offre["id"] == selected_id

)


# ==========================================
# OFFER DETAILS
# ==========================================

col1, col2, col3, col4 = st.columns(4)

with col1:

    st.caption("Entreprise")

    st.write(
        selected_offer.get(
            "entreprise",
            "-"
        )
    )

with col2:

    st.caption("Ville")

    st.write(
        selected_offer.get(
            "ville",
            "-"
        )
    )

with col3:

    st.caption("Contrat")

    st.write(
        selected_offer.get(
            "typeContrat",
            "-"
        )
    )

with col4:

    st.caption("Métier de l'offre")

    st.write(
        selected_offer.get("metier") or "-"
    )


selected_offer_description = selected_offer.get("description")

with st.expander("Description du poste"):

    if (
        isinstance(selected_offer_description, str)
        and selected_offer_description.strip()
    ):

        render_multiline_text(selected_offer_description)

    else:

        st.caption("Aucune description renseignée pour cette offre.")


st.divider()


# ==========================================
# MATCHING BUTTON
# ==========================================

analyse_requested = st.button(
    "Analyser les candidats",
    type="primary",
    key="analyser-candidats",
    use_container_width=True
)

# Once an analysis has been run, selecting another offer refreshes the
# results automatically instead of hiding them.
offer_changed_after_analysis = (
    "matching_result" in st.session_state
    and st.session_state.get("matching_offer_id") != selected_id
)

if analyse_requested or offer_changed_after_analysis:

    with st.spinner(
        "Analyse des profils en cours..."
    ):

        result, error = fetch_matching(
            selected_id
        )


    if error:

        st.error(
            "Erreur lors de l'analyse."
        )

        st.code(error)

    else:

        st.session_state[
            "matching_result"
        ] = result

        st.session_state[
            "matching_offer_id"
        ] = selected_id


# ==========================================
# DISPLAY RESULTS
# ==========================================

if (

    "matching_result" in st.session_state

    and st.session_state[
        "matching_offer_id"
    ] == selected_id

):

    result = st.session_state[
        "matching_result"
    ]

    candidats = result.get(
        "candidats",
        []
    )


    if not candidats:

        st.warning(
            "Aucun candidat n'a été trouvé "
            "pour cette offre."
        )

        st.stop()


    # ======================================
    # STATISTICS
    # ======================================

    st.divider()

    st.markdown(
        "### Résultats du matching"
    )


    scores = [

        candidat.get(
            "score",
            0
        )

        for candidat in candidats

    ]


    best_score = max(scores)

    average_score = sum(scores) / len(scores)


    col1, col2, col3 = st.columns(3)

    with col1:

        render_metric(
            "Candidats analysés",
            len(candidats)
        )

    with col2:

        render_metric(
            "Meilleur score",
            f"{best_score:.2f}%"
        )

    with col3:

        render_metric(
            "Score moyen",
            f"{average_score:.2f}%"
        )


    st.divider()


    # ======================================
    # FILTER
    # ======================================

    minimum_score = st.slider(
        "Score minimum",
        min_value=0,
        max_value=100,
        value=0,
        step=5
    )


    filtered_candidates = [

        candidat

        for candidat in candidats

        if candidat.get(
            "score",
            0
        ) >= minimum_score

    ]


    st.caption(
        f"{len(filtered_candidates)} profil(s) "
        "correspondent aux critères."
    )


    # ======================================
    # CANDIDATE LIST
    # ======================================

    for rank, candidate in enumerate(

        filtered_candidates,

        start=1

    ):

        render_candidate_card(
            candidate,
            rank
        )


        with st.expander(
            "Consulter le profil"
        ):

            render_profile(
                candidate,
                result.get(
                    "offre",
                    {}
                )
            )


# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "TalentMatch | Plateforme d'aide au recrutement"
)
