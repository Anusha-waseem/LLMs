# Required packages (run once if not already installed):
# pip install datasets pandas pyarrow tqdm tree-sitter tree-sitter-python tree-sitter-javascript \
#            tree-sitter-java tree-sitter-cpp tree-sitter-go tree-sitter-typescript

import multiprocessing
from multiprocessing import Pool, cpu_count
from functools import partial
from pathlib import Path
import pandas as pd
from tqdm import tqdm
from datasets import load_dataset
from tree_sitter import Parser, Node

# ────────────────────────────────────────────────
# Tree-sitter languages (direct module usage - correct for recent versions)
# ────────────────────────────────────────────────
import tree_sitter_python as ts_python
import tree_sitter_javascript as ts_js
import tree_sitter_java as ts_java
import tree_sitter_cpp as ts_cpp
import tree_sitter_go as ts_go
import tree_sitter_typescript as ts_ts

LANG_MAP = {
    "python":     ts_python,
    "javascript": ts_js,
    "java":       ts_java,
    "cpp":        ts_cpp,
    "go":         ts_go,
    "typescript": ts_ts,
}

DATASET_LANG_TO_KEY = {
    "Python":     "python",
    "JavaScript": "javascript",
    "Java":       "java",
    "Cpp":        "cpp",
    "Go":         "go",
    "TypeScript": "typescript",
}

# ────────────────────────────────────────────────
# Helper: find enclosing function/method/class
# ────────────────────────────────────────────────
def find_enclosing(node: Node, code_bytes: bytes) -> dict | None:
    current = node.parent
    while current and current.type != "program":
        node_type = current.type
        name_node = current.child_by_field_name("name")

        if node_type in [
            "function_definition", "method_definition", "function_declaration",
            "method_declaration", "class_declaration", "class_definition",
            "arrow_function", "struct_specifier", "declaration"
        ]:
            name = (
                code_bytes[name_node.start_byte:name_node.end_byte].decode("utf-8", errors="ignore")
                if name_node else "anonymous"
            )
            return {"type": node_type, "name": name}
        current = current.parent
    return None


# ────────────────────────────────────────────────
# Process one file (this runs in worker processes)
# ────────────────────────────────────────────────
def extract_comments_from_file(item) -> list[dict]:
    dataset_lang = item.get("lang")
    lang_key = DATASET_LANG_TO_KEY.get(dataset_lang)
    if not lang_key or lang_key not in LANG_MAP:
        return []

    code = item["content"]
    if len(code.strip()) < 80:
        return []

    code_bytes = bytes(code, "utf-8")

    # ─── Important fix: new tree-sitter API ───
    try:
        parser = Parser(LANG_MAP[lang_key])           # ← correct way in 0.22+
        tree = parser.parse(code_bytes)
    except Exception:
        return []

    comments = []

    def visit(node: Node):
        if node.type in ["comment", "line_comment", "block_comment"]:
            text = code_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="ignore").strip()
            if len(text) <= 1:
                return

            enclosing = find_enclosing(node, code_bytes)
            comments.append({
                "repo":           item["repo_name"],
                "file":           item["path"],
                "lang":           dataset_lang,
                "comment":        text,
                "line":           node.start_point[0] + 1,
                "method_class":   enclosing["name"] if enclosing else "top-level",
                "enclosing_type": enclosing["type"] if enclosing else None,
                "file_size_bytes": len(code_bytes),
            })

        for child in node.children:
            visit(child)

    visit(tree.root_node)
    return comments


# ────────────────────────────────────────────────
# Main
# ────────────────────────────────────────────────
def main():
    output_path = Path("github_inline_comments_with_context.parquet")
    output_path.parent.mkdir(exist_ok=True)

    lang_to_dir = {
        "Python":     "python",
        "JavaScript": "javascript",
        "Java":       "java",
        "Cpp":        "cpp",
        "Go":         "go",
        "TypeScript": "typescript",
    }

    num_workers = max(1, cpu_count() - 2)
    print(f"Starting with {num_workers} workers (your CPU has {cpu_count()} threads)")

    total_comments_all = 0

    for dataset_lang, dir_name in lang_to_dir.items():
        print(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"  Processing: {dataset_lang}  (data_dir = data/{dir_name})")
        print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

        try:
            ds = load_dataset(
                "bigcode/the-stack",
                data_dir=f"data/{dir_name}",
                split="train",
                streaming=True,
            )
        except Exception as e:
            print(f"Failed loading {dataset_lang}: {e}")
            if "access" in str(e).lower() or "gated" in str(e).lower():
                print(" → https://huggingface.co/datasets/bigcode/the-stack")
                print(" → Log in → Accept terms / request access")
            continue

        chunk = []
        lang_files = 0
        lang_comments = 0

        with Pool(num_workers, maxtasksperchild=1) as pool:  # maxtasksperchild helps stability
            process_fn = partial(extract_comments_from_file)

            for comment_list in tqdm(
                pool.imap_unordered(process_fn, ds),
                desc=f"{dataset_lang}",
                unit="file"
            ):
                lang_files += 1
                if comment_list:
                    chunk.extend(comment_list)
                    lang_comments += len(comment_list)
                    total_comments_all += len(comment_list)

                # Save periodically
                if len(chunk) >= 6000 or lang_files % 15000 == 0:
                    if chunk:
                        df_new = pd.DataFrame(chunk)
                        if output_path.exists():
                            df_old = pd.read_parquet(output_path)
                            df = pd.concat([df_old, df_new], ignore_index=True)
                            df = df.drop_duplicates(subset=["repo", "file", "line"])
                        else:
                            df = df_new
                        df.to_parquet(output_path, index=False, compression="snappy")
                        print(f"  → Saved | Total unique comments: {len(df):,}")
                        chunk = []

        # Final save for this language
        if chunk:
            df_new = pd.DataFrame(chunk)
            if output_path.exists():
                df_old = pd.read_parquet(output_path)
                df = pd.concat([df_old, df_new], ignore_index=True)
                df = df.drop_duplicates(subset=["repo", "file", "line"])
            else:
                df = df_new
            df.to_parquet(output_path, index=False, compression="snappy")

        print(f"Finished {dataset_lang}:")
        print(f"  Files scanned: {lang_files:,}")
        print(f"  Comments found: {lang_comments:,}")

    print("\n" + "="*60)
    print("Extraction complete!")
    print(f"Total comments extracted across all languages: {total_comments_all:,}")
    print(f"Output file: {output_path.absolute()}")
    print("="*60)


if __name__ == "__main__":
    main()