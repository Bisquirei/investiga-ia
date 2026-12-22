import os
import requests
import streamlit as st
from google import genai

st.set_page_config(page_title="InvestigaIA", page_icon="🔎", layout="centered")
st.title("🔎 InvestigaIA")
st.caption("Busca en la web con Tavily y redacta fuentes con Gemini.")

if "consultas" not in st.session_state:
    st.session_state.consultas = 0
if "mensajes" not in st.session_state:
    st.session_state.mensajes = []

MAX_CONSULTAS = 5
restantes = MAX_CONSULTAS - st.session_state.consultas

with st.sidebar:
    modo = st.radio(
        "Modo de respuesta",
        ["Resumen rápido", "Investigación profunda", "Comparador"],
    )
    st.metric("Consultas restantes", restantes)
    if st.button("Limpiar historial"):
        st.session_state.mensajes = []
        st.rerun()

def buscar_web(query: str, max_results: int = 4) -> list[dict]:
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        return []
    r = requests.post(
        "https://api.tavily.com/search",
        json={"api_key": api_key, "query": query, "max_results": max_results},
        timeout=20,
    )
    r.raise_for_status()
    return r.json().get("results", [])

def sintetizar_con_gemini(pregunta: str, modo: str, fuentes: list[dict]) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return "Falta `GEMINI_API_KEY` en tus variables de entorno."
    if not fuentes:
        return "No encontré fuentes en Tavily (revisa `TAVILY_API_KEY` o intenta otra consulta)."

    contexto = "\n\n".join(
        f"[{i+1}] {f.get('title', 'Sin título')} | {f.get('url', '')}\n{f.get('content', '')[:1200]}"
        for i, f in enumerate(fuentes)
    )

    instruccion_modo = {
        "Resumen rápido": "Responde en máximo 5 viñetas cortas y directas.",
        "Investigación profunda": "Entrega un reporte por secciones claras con pros, contras y matices.",
        "Comparador": "Compara los puntos clave en una tabla Markdown si aplica.",
    }[modo]

    prompt = (
        f"Eres un asistente de investigación. {instruccion_modo}\n"
        "Usa SOLO la información de las fuentes proporcionadas; si algo no está ahí, dilo.\n"
        "Cita cada afirmación con enlaces Markdown [Título](URL).\n\n"
        f"Pregunta: {pregunta}\n\n"
        f"Fuentes:\n{contexto}"
    )

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    return resp.text or "No se generó respuesta."

for msg in st.session_state.mensajes:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

pregunta = st.chat_input("¿Qué quieres investigar hoy?")
if pregunta:
    if restantes <= 0:
        st.warning("Alcanzaste el límite de consultas de esta sesión.")
        st.stop()

    st.session_state.mensajes.append({"role": "user", "content": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)

    with st.chat_message("assistant"):
        max_res = 6 if modo == "Investigación profunda" else 4
        with st.status("Investigando...", expanded=True) as status:
            st.write("Consultando Tavily...")
            fuentes = buscar_web(pregunta, max_results=max_res)
            st.write(f"Sintetizando {len(fuentes)} fuentes con Gemini...")
            respuesta = sintetizar_con_gemini(pregunta, modo, fuentes)
            status.update(label="Listo", state="complete", expanded=False)

        st.markdown(respuesta)

    st.session_state.consultas += 1
    st.session_state.mensajes.append({"role": "assistant", "content": respuesta})
