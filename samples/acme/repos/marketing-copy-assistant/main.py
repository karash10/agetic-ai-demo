import streamlit as st
import openai

st.title("Campaign copy assistant")
brief = st.text_area("Brief")
if st.button("Draft"):
    out = openai.OpenAI().chat.completions.create(model="gpt-4o", messages=[{"role": "user", "content": brief}])
    st.write(out.choices[0].message.content)
