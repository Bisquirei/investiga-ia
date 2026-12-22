import json
import os
import re
import time
import uuid
import requests
import streamlit as st
import streamlit.components.v1 as components
from google import genai

# 1. Configuración de página
st.set_page_config(
    page_title="InvestigaIA",
    page_icon="✨",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 2. CSS con acomodo limpio estilo Gemini
st.markdown(
    """
    <style>
    .stApp {
        background: #0e1117;
        color: #e6edf3;
    }

    [data-testid="stSidebar"] {
        background: #131314;
        border-right: 1px solid rgba(255, 255, 255, 0.08);
    }

    [data-testid="stSidebar"] > div:first-child {
        display: flex;
        flex-direction: column;
        height: 100vh;
    }

    [data-testid="stSidebar"] .block-container {
        padding-top: 0.9rem;
        padding-bottom: 0.7rem;
        padding-left: 0.7rem;
        padding-right: 0.7rem;
        display: flex;
        flex-direction: column;
        flex: 1;
        min-height: 0;
    }

    .main .block-container {
        max-width: 840px;
        padding-top: 1.8rem;
        padding-bottom: 5rem;
    }

    /* Fila superior "Todo" + filtro */
    .todo-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        color: #c4c7c5;
        font-size: 0.85rem;
        padding: 0.25rem 0.45rem 0.55rem 0.45rem;
        margin-bottom: 0.25rem;
    }

    /* Lista vertical de conversaciones */
    .conv-item button {
        width: 100% !important;
        text-align: left !important;
        justify-content: flex-start !important;
        background: transparent !important;
        border: none !important;
        border-radius: 999px !important;
        color: #e3e3e3 !important;
        font-size: 0.86rem !important;
        font-weight: 400 !important;
        padding: 0.52rem 0.85rem !important;
        margin-bottom: 0.14rem !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
    }
    .conv-item button:hover {
        background: rgba(255, 255, 255, 0.06) !important;
    }
    .conv-active button {
        background: #232426 !important;
        color: #ffffff !important;
        font-weight: 500 !important;
    }

    /* Pie inferior estilo avatar + engrane */
    .footer-bar {
        margin-top: auto;
        padding-top: 0.65rem;
        border-top: 1px solid rgba(255, 255, 255, 0.08);
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.5rem;
    }
    .avatar-pill {
        display: flex;
        align-items: center;
        gap: 0.6rem;
        min-width: 0;
    }
    .avatar-circle {
        width: 30px;
        height: 30px;
        border-radius: 999px;
        background: #5b21b6;
        color: #ffffff;
        font-weight: 700;
        font-size: 0.85rem;
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
    }
    .avatar-name {
        color: #e3e3e3;
        font-size: 0.86rem;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    /* Encabezado principal */
    .app-header {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: 1rem;
        padding-bottom: 0.85rem;
        margin-bottom: 1.3rem;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    }
    .app-title {
        font-size: 1.35rem;
        font-weight: 700;
        margin: 0;
        color: #f0f6fc;
    }
    .app-subtitle {
        font-size: 0.85rem;
        color: #8b949e;
        margin: 0.15rem 0 0 0;
    }

    [data-testid="stChatMessage"] {
        background: rgba(255, 255, 255, 0.025);
        border: 1px solid rgba(255, 255, 255, 0.06);
        border-radius: 12px;
        padding: 0.9rem 1.1rem;
        margin-bottom: 0.7rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# 3. Clientes y claves
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not TAVILY_API_KEY or not GEMINI_API_KEY:
    st.error("Faltan las variables de entorno TAVILY_API_KEY o GEMINI_API_KEY.")
    st.stop()

client = genai.Client(api_key=GEMINI_API_KEY)

MAX_CONSULTAS = 10
VENTANA_RECARGA_SEG = 30 * 60

# 4. Identificador de visitante en URL
vid = st.query_params.get("vid")
if not vid:
    vid = uuid.uuid4().hex[:12]
    st.query_params["vid"] = vid


@st.cache_resource
def get_store() -> dict:
    return {}


store = get_store()
if vid not in store:
    primer_chat_id = uuid.uuid4().hex[:8]
    store[vid] = {
        "visitas": 0,
        "consultas_usadas": 0,
        "reset_at": None,
        "chat_activo": primer_chat_id,
        "chats": {
            primer_chat_id: {
                "titulo": "Nueva conversación",
                "mensajes": [],
                "actualizado": time.time(),
            }
        },
    }

if "visita_contada" not in st.session_state:
    store[vid]["visitas"] += 1
    st.session_state.visita_contada = True

user_data = store[vid]

# Migración segura si existe sesión previa en caché
user_data.setdefault("visitas", 0)
user_data.setdefault("consultas_usadas", 0)
user_data.setdefault("reset_at", None)

if "chats" not in user_data or not isinstance(user_data["chats"], dict) or not user_data["chats"]:
    primer_chat_id = uuid.uuid4().hex[:8]
    mensajes_previos = user_data.pop("mensajes", [])
    user_data["chats"] = {
        primer_chat_id: {
            "titulo": "Conversación anterior" if mensajes_previos else "Nueva conversación",
            "mensajes": mensajes_previos,
            "actualizado": time.time(),
        }
    }
    user_data["chat_activo"] = primer_chat_id

if user_data.get("chat_activo") not in user_data["chats"]:
    user_data["chat_activo"] = next(iter(user_data["chats"]))

# Revisar recarga de 30 min
ahora = time.time()
if user_data["reset_at"] is not None and ahora >= user_data["reset_at"]:
    user_data["consultas_usadas"] = 0
    user_data["reset_at"] = None


def formato_restante(segundos: float) -> str:
    total = max(0, int(segundos))
    mins, segs = divmod(total, 60)
    return f"{mins:02d}:{segs:02d}"


def render_countdown_js(reset_at: float, label: str = "Recarga", height: int = 44):
    restante = max(0, int(reset_at - time.time()))
    html = f"""
    <div style="
        font-family: system-ui, -apple-system, sans-serif;
        background: rgba(210, 153, 34, 0.14);
        border: 1px solid rgba(210, 153, 34, 0.38);
        color: #f2cc60;
        padding: 7px 10px;
        border-radius: 10px;
        font-size: 12px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    ">
        <span>{label}</span>
        <b id="cd-timer" style="font-variant-numeric: tabular-nums;">--:--</b>
    </div>
    <script>
        (function() {{
            let secs = {restante};
            const el = document.getElementById("cd-timer");
            function draw() {{
                const s = Math.max(0, secs);
                const m = String(Math.floor(s / 60)).padStart(2, "0");
                const r = String(s % 60).padStart(2, "0");
                el.textContent = m + ":" + r;
                if (s <= 0) {{
                    clearInterval(iv);
                    el.textContent = "00:00";
                    window.parent.location.reload();
                }}
                secs -= 1;
            }}
            draw();
            const iv = setInterval(draw, 1000);
        }})();
    </script>
    """
    components.html(html, height=height)


def crear_nuevo_chat():
    nuevo_id = uuid.uuid4().hex[:8]
    user_data["chats"][nuevo_id] = {
        "titulo": "Nueva conversación",
        "mensajes": [],
        "actualizado": time.time(),
    }
    user_data["chat_activo"] = nuevo_id


# 5. Barra lateral exactamente como la captura
with st.sidebar:
    st.markdown(
        """
        <div class="todo-header">
            <span>Todo</span>
            <span title="Conversaciones">⧖</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    chats_ordenados = sorted(
        user_data["chats"].items(),
        key=lambda item: item[1]["actualizado"],
        reverse=True,
    )

    for cid, info in chats_ordenados:
        es_actual = cid == user_data["chat_activo"]
        clase = "conv-item conv-active" if es_actual else "conv-item"
        st.markdown(f'<div class="{clase}">', unsafe_allow_html=True)
        if st.button(info["titulo"], key=f"sel_{cid}", use_container_width=True):
            user_data["chat_activo"] = cid
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    restantes = max(0, MAX_CONSULTAS - user_data["consultas_usadas"])
    if user_data["reset_at"] is not None and ahora < user_data["reset_at"]:
        st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
        render_countdown_js(user_data["reset_at"])

    # Pie inferior: Avatar + nombre y engrane de ajustes/acciones
    col_perfil, col_gear = st.columns([0.82, 0.18], gap="small")
    with col_perfil:
        st.markdown(
            f"""
            <div class="footer-bar" style="border-top:none;padding-top:0.35rem;margin-top:0.4rem;">
                <div class="avatar-pill">
                    <div class="avatar-circle">I</div>
                    <div class="avatar-name">InvestigaIA · {restantes}/{MAX_CONSULTAS}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_gear:
        st.markdown("<div style='height:0.45rem'></div>", unsafe_allow_html=True)
        with st.popover("⚙", help="Opciones"):
            if st.button("Nuevo chat", use_container_width=True):
                crear_nuevo_chat()
                st.rerun()

            modo_actual = st.session_state.get("modo_guardado", "Automático")
            opciones_modo = ["Automático", "Resumen rápido", "Investigación profunda", "Comparador"]
            if modo_actual not in opciones_modo:
                modo_actual = "Automático"
            modo_elegido = st.radio(
                "Estilo de respuesta",
                opciones_modo,
                index=opciones_modo.index(modo_actual),
            )
            st.session_state["modo_guardado"] = modo_elegido

            st.caption(f"Visitas: {user_data['visitas']} · ID: {vid}")
            if st.button("Eliminar chat activo", use_container_width=True):
                del user_data["chats"][user_data["chat_activo"]]
                if not user_data["chats"]:
                    crear_nuevo_chat()
                else:
                    user_data["chat_activo"] = next(iter(user_data["chats"]))
                st.rerun()

modo = st.session_state.get("modo_guardado", "Automático")


# 6. Funciones auxiliares inteligentes (investigación + charla diaria)
def es_saludo(texto: str) -> bool:
    limpio = re.sub(r"[¡!¿?.,;:]", "", texto.lower()).strip()
    saludos = {
        "hola", "holi", "holaa", "holaaa", "hey", "ey", "hello", "hi",
        "buenas", "buenos dias", "buenos días", "buenas tardes", "buenas noches",
        "que onda", "qué onda", "que tal", "qué tal", "que pasa", "qué pasa",
        "saludos", "wena", "buen dia", "buen día", "alo", "aló", "ola",
    }
    if limpio in saludos:
        return True
    palabras = limpio.split()
    if len(palabras) <= 4 and any(
        limpio.startswith(s + " ") for s in ("hola", "hey", "buenas", "que onda", "qué onda", "que tal", "qué tal")
    ):
        return True
    return False


def planificar_respuesta(pregunta: str, historial: list[dict], modo: str) -> dict:
    """Decide si conviene buscar en internet o responder directo, respetando cambios de tema."""
    ultimos = historial[-6:]
    resumen_previo = "\n".join(
        f"{'Usuario' if m['role'] == 'user' else 'IA'}: {m['content'][:260]}" for m in ultimos
    ) or "(Sin historial previo)"

    prompt = f"""Analiza la nueva pregunta del usuario considerando el historial reciente.
1. Si el usuario hace una pregunta de seguimiento (ej. "¿y cómo funciona?", "¿por qué?", "dame ejemplos"), mantén el tema anterior.
2. Si el usuario cambia de tema por completo (ej. antes hablaba del amor y ahora pregunta de cocina, código, películas o datos curiosos), cambia al nuevo tema sin forzar el anterior.
3. Decide si requiere búsqueda web actualizada en Tavily (`necesita_busqueda`: true) o si es una duda general, cotidiana, de lógica, redacción, programación, consejos o explicación conceptual que puedes responder directamente (`necesita_busqueda`: false).
   - Nota: Si el modo elegido es "Investigación profunda" o "Comparador", prefiere `necesita_busqueda`: true salvo que sea algo puramente personal o creativo.

Responde ÚNICAMENTE con un JSON válido con este formato exacto:
{{"necesita_busqueda": true, "query": "consulta corta para buscador web"}}

Historial reciente:
{resumen_previo}

Modo actual: {modo}
Nueva pregunta: {pregunta}"""

    try:
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        raw = (resp.text or "").strip()
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
            return {
                "necesita_busqueda": bool(data.get("necesita_busqueda", True)),
                "query": str(data.get("query") or pregunta).strip(),
            }
    except Exception:
        pass

    return {"necesita_busqueda": True, "query": pregunta}


def buscar_tavily(query: str, profundo: bool = False) -> list[dict]:
    url = "https://api.tavily.com/search"
    payload = {
        "api_key": TAVILY_API_KEY,
        "query": query,
        "search_depth": "advanced" if profundo else "basic",
        "max_results": 6 if profundo else 4,
    }
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()
    return resp.json().get("results", [])


def generar_respuesta_gemini(
    pregunta: str,
    modo: str,
    historial: list[dict],
    fuentes: list[dict] | None = None,
    query_usada: str = "",
) -> str:
    memoria = "\n".join(
        f"{'Usuario' if m['role'] == 'user' else 'Asistente'}: {m['content'][:450]}"
        for m in historial[-8:]
    )

    guia_modo = {
        "Automático": "Responde en español de forma natural, clara, útil y directa, adaptando el formato (párrafos cortos, listas o pasos) a lo que pide el usuario.",
        "Resumen rápido": "Responde en español de forma clara, directa y breve usando viñetas.",
        "Investigación profunda": "Redacta un análisis completo y bien estructurado en español con subtítulos y detalles clave.",
        "Comparador": "Compara opciones, pros/contras o posturas usando una tabla Markdown y una conclusión clara.",
    }[modo]

    if fuentes:
        contexto_web = "\n\n".join(
            f"[{i+1}] {f.get('title', 'Sin título')} ({f.get('url', '')})\n{f.get('content', '')}"
            for i, f in enumerate(fuentes)
        )
        prompt = f"""Eres InvestigaIA, un asistente versátil como ChatGPT y Gemini: sirves tanto para investigar temas a fondo como para resolver cualquier duda cotidiana, curiosidades, consejos o explicaciones.
- Mantén el hilo de la conversación si la pregunta continúa lo anterior, pero permite cambiar de tema libremente si el usuario pregunta otra cosa.
- Apóyate en las fuentes web proporcionadas para datos actuales o verificables y cítalas con [1], [2], etc. También puedes complementar con conocimiento general útil.
- Estilo: {guia_modo}

Historial reciente:
{memoria}

Pregunta del usuario: {pregunta}
Búsqueda realizada: {query_usada}

Fuentes web:
{contexto_web}
"""
    else:
        prompt = f"""Eres InvestigaIA, un asistente versátil como ChatGPT y Gemini: ayudas con dudas diarias, explicaciones sencillas, ideas, consejos, programación, estudios o cualquier tema que pregunte el usuario.
- Mantén el hilo de la conversación si la pregunta continúa lo anterior, pero permite cambiar de tema libremente si el usuario pregunta otra cosa.
- No inventes citas ni enlaces.
- Estilo: {guia_modo}

Historial reciente:
{memoria}

Pregunta del usuario: {pregunta}
"""

    try:
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        return resp.text
    except Exception as e:
        return f"Hubo un problema al generar la respuesta con Gemini: `{e}`"


# 7. Área principal
chat_actual = user_data["chats"][user_data["chat_activo"]]
mensajes_actuales = chat_actual["mensajes"]

st.markdown(
    f"""
    <div class="app-header">
        <div>
            <h1 class="app-title">InvestigaIA</h1>
            <p class="app-subtitle">Asistente para investigar en la web y resolver cualquier duda diaria</p>
        </div>
        <span style="font-size:0.82rem;color:#8b949e;">{modo}</span>
    </div>
    """,
    unsafe_allow_html=True,
)

sugerencia_elegida = None
if not mensajes_actuales:
    st.caption("Sugerencias para empezar")
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("¿Qué es el amor y cómo funciona?", use_container_width=True):
            sugerencia_elegida = "¿Qué es el amor y cómo funciona en el cerebro?"
    with c2:
        if st.button("¿Por qué bostezamos?", use_container_width=True):
            sugerencia_elegida = "¿Por qué bostezamos y por qué se contagia?"
    with c3:
        if st.button("Novedades del James Webb", use_container_width=True):
            sugerencia_elegida = "Últimos descubrimientos del telescopio James Webb"

for msg in mensajes_actuales:
    avatar = "🧑" if msg["role"] == "user" else "✨"
    with st.chat_message(msg["role"], avatar=avatar):
        st.markdown(msg["content"])

prompt_usuario = st.chat_input("Pregunta lo que sea o investiga un tema...")
pregunta = sugerencia_elegida or prompt_usuario

if pregunta:
    ahora = time.time()

    if user_data["reset_at"] is not None and ahora >= user_data["reset_at"]:
        user_data["consultas_usadas"] = 0
        user_data["reset_at"] = None

    if user_data["consultas_usadas"] >= MAX_CONSULTAS:
        if user_data["reset_at"] is None:
            user_data["reset_at"] = ahora + VENTANA_RECARGA_SEG
        rest_str = formato_restante(user_data["reset_at"] - ahora)
        msg_limite = f"Límite alcanzado (10/10). Próxima recarga en 30 minutos (faltan **{rest_str}**)."
        mensajes_actuales.append({"role": "user", "content": pregunta})
        mensajes_actuales.append({"role": "assistant", "content": msg_limite})
        with st.chat_message("user", avatar="🧑"):
            st.markdown(pregunta)
        with st.chat_message("assistant", avatar="✨"):
            st.warning(msg_limite)
        if sugerencia_elegida:
            st.rerun()
        st.stop()

    # Cada mensaje enviado cuenta como 1 consulta sin importar el chat
    user_data["consultas_usadas"] += 1
    if user_data["consultas_usadas"] >= MAX_CONSULTAS and user_data["reset_at"] is None:
        user_data["reset_at"] = ahora + VENTANA_RECARGA_SEG

    if chat_actual["titulo"] == "Nueva conversación" and not es_saludo(pregunta):
        titulo_limpio = pregunta.strip()
        chat_actual["titulo"] = (titulo_limpio[:34] + "...") if len(titulo_limpio) > 34 else titulo_limpio

    chat_actual["actualizado"] = ahora
    mensajes_actuales.append({"role": "user", "content": pregunta})

    with st.chat_message("user", avatar="🧑"):
        st.markdown(pregunta)

    with st.chat_message("assistant", avatar="✨"):
        if es_saludo(pregunta):
            respuesta = (
                "¡Hola! 👋 ¿Qué quieres investigar o qué duda tienes hoy?"
            )
            st.markdown(respuesta)
        else:
            plan = planificar_respuesta(pregunta, mensajes_actuales[:-1], modo)
            fuentes = []

            if plan["necesita_busqueda"]:
                with st.status("Investigando en la web...", expanded=False) as status:
                    fuentes = buscar_tavily(
                        plan["query"],
                        profundo=(modo == "Investigación profunda"),
                    )
                    respuesta = generar_respuesta_gemini(
                        pregunta, modo, mensajes_actuales[:-1], fuentes=fuentes, query_usada=plan["query"]
                    )
                    status.update(label="Listo", state="complete", expanded=False)
            else:
                with st.spinner("Pensando..."):
                    respuesta = generar_respuesta_gemini(
                        pregunta, modo, mensajes_actuales[:-1], fuentes=None
                    )

            st.markdown(respuesta)
            if fuentes:
                with st.expander(f"Fuentes ({len(fuentes)})"):
                    for i, f in enumerate(fuentes, 1):
                        st.markdown(f"[{i}] [{f.get('title', 'Fuente')}]({f.get('url', '')})")

        if user_data["consultas_usadas"] >= MAX_CONSULTAS:
            rest_str = formato_restante(user_data["reset_at"] - time.time())
            st.info(f"Has usado tus 10 consultas. Próxima recarga en 30 minutos (**{rest_str}**).")

    mensajes_actuales.append({"role": "assistant", "content": respuesta})
    if sugerencia_elegida:
        st.rerun()
