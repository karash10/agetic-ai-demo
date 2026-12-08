import Anthropic from "@anthropic-ai/sdk";

// NOTE: this key is deliberately fake. It exists so the scanner has a hardcoded credential to find.
const apiKey = "sk-ant-FAKEFAKEFAKEFAKEFAKEFAKE1234";
const client = new Anthropic({ apiKey });

export async function rank(resume: string) {
  const msg = await client.messages.create({
    model: "claude-sonnet-4-20250514",
    max_tokens: 200,
    messages: [{ role: "user", content: `Score this resume 1-10: ${resume}` }],
  });
  return msg;
}
