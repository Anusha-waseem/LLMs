from transformers import pipeline
import torch

# -----------------------------
# Available models
# -----------------------------
print("Available small Llama / code models you can try (one by one):")
print("1. TinyLlama/TinyLlama-1.1B-Chat-v1.0")
print("2. Qwen/Qwen2.5-1.5B-Instruct")
print("3. mistralai/Mistral-7B-Instruct-v0.2")
print("4. Salesforce/codet5-small")
print("5. Salesforce/codet5-base")
print("6. codeparrot/codeparrot-small")
print("7. codeparrot/codeparrot-medium")
print("8. bigcode/starcoder-tiny")
print("9. bigcode/starcoder-base")
print("10. EleutherAI/gpt-j-6B")
print("11. bigscience/bloom-560m")
print("12. microsoft/phi-3-mini-4k-instruct")

print("\nType the full model ID or number, then Enter.")
print("After loading, you can enter inline source code comments.")
print("The model will detect sentiment, emotion, and toxicity labels.\n")

# -----------------------------
# Model selection
# -----------------------------
model_choice = input("Which model do you want to load? ").strip()

model_map = {
    "1": "TinyLlama/TinyLlama-1.1B-Chat-v1.0",       # Small general‑purpose LLaMA derivative
    "2": "google/gemma-3-1b-it",                    # Gemma 3 1B instruction tuned
    "3": "google/gemma-3-270m-it",                  # Very tiny Gemma variant (fast on CPU)
    "4": "microsoft/phi-3-mini-4k-instruct",        # Small instruction LLM
    "5": "Qwen/Qwen2-0.5B-Instruct",                # Tiny Qwen (very CPU friendly)
    "6": "Qwen/Qwen3-0.6B-Instruct",                # Small Qwen3 variant
    "7": "bigscience/bloomz-560m",                  # BloomZ 560M — capable and lightweight
    "8": "Salesforce/codet5-small"                  # CodeT5 small — lighter for code comments
}



model_id = model_map.get(model_choice, model_choice)
print(f"\nLoading {model_id} ... (may take a few minutes the first time)")

# -----------------------------
# Load pipeline
# -----------------------------
try:
    pipe = pipeline(
        task="text-generation",
        model=model_id,
        device="cpu",
        torch_dtype=torch.float32,
        trust_remote_code=True,
        pad_token_id=0  # suppresses warning
    )

    print("\nModel loaded successfully! You can start inputting code comments.\n")
    print("(Type 'quit', 'exit', or 'q' to stop)\n")

    # -----------------------------
    # Chat loop
    # -----------------------------
    while True:
        user_input = input("You: ").strip()
        if user_input.lower() in ["quit", "exit", "q"]:
            print("Goodbye!")
            break

        if user_input.startswith("//") or user_input.startswith("#") or user_input.startswith("/*"):
            prompt = f"""Analyze the following code comment and describe its sentiment, emotion, or any toxicity if present:

Code Comment:
{user_input}

Answer:"""
        else:
            prompt = f"""### Instruction:
Detect the sentiment (positive/negative/neutral), emotion (happy/angry/sad/neutral), 
and toxicity (toxic/non-toxic) of the following text. 
Respond **only with labels in this format**: Sentiment: ___; Emotion: ___; Toxicity: ___

### Text:
{user_input}

### Answer:
"""

        response = pipe(
            prompt,
            max_new_tokens=50,
            do_sample=True,
            temperature=0.3,
            eos_token_id=pipe.tokenizer.eos_token_id
        )

        generated_text = response[0]["generated_text"]
        assistant_reply = generated_text.replace(prompt, "").strip()

        print("Model:", assistant_reply)
        print("-" * 70)

except Exception as e:
    print(f"Error loading model: {e}")
    print("Possible reasons: not enough RAM, model not approved on HF, or network issue.")
