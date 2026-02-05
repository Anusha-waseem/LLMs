import os
import re
import json
import pandas as pd
import subprocess
from pathlib import Path

# Python AST parser
import ast

# Optional: Java parser
try:
    import javalang
except ImportError:
    javalang = None  # Will fallback to regex for Java if missing

# ===============================
# Configuration
# ===============================
LANGUAGES = ["Python", "Java", "JavaScript", "C++", "Go"]

LANG_SOURCE_DIRS = {
    "Python": ["src", "lib", "app"],
    "Java": ["src/main/java"],
    "JavaScript": ["src", "lib"],
    "C++": ["src", "lib", "include"],
    "Go": [""]
}

LANG_TEST_DIRS = {
    "Python": ["test", "tests", "unittest"],
    "Java": ["src/test/java"],
    "JavaScript": ["test", "tests", "__tests__"],
    "C++": ["test", "tests", "unit"],
    "Go": [""]
}

LANG_EXTENSIONS = {
    "Python": [".py"],
    "Java": [".java"],
    "JavaScript": [".js", ".ts"],
    "C++": [".cpp", ".c", ".h", ".hpp"],
    "Go": [".go"],
}

MULTILINE_REGEX = {
    "Python": ('"""', '"""'),
    "Java": ('/*', '*/'),
    "JavaScript": ('/*', '*/'),
    "C++": ('/*', '*/'),
    "Go": ('/*', '*/')
}

SINGLE_COMMENT_REGEX = {
    "Python": re.compile(r"#.*"),
    "Java": re.compile(r"//.*"),
    "JavaScript": re.compile(r"//.*"),
    "C++": re.compile(r"//.*"),
    "Go": re.compile(r"//.*")
}

BATCH_SIZE = 10
CLONE_BASE = "cloned_repos"

# ===============================
# Clone repo if missing
# ===============================
def clone_repo_if_needed(repo_url, clone_dir):
    path = Path(clone_dir)
    if path.exists():
        return path
    print(f"Cloning {repo_url} → {clone_dir}")
    subprocess.run(["git", "clone", "--depth", "1", repo_url, clone_dir])
    return path

# ===============================
# Python: extract comments using AST
# ===============================
def extract_python_comments(file_path):
    comments = []
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            code = f.read()
        tree = ast.parse(code)
    except Exception as e:
        print(f"⚠ Could not parse Python file {file_path}: {e}")
        return comments

    class_stack = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            class_stack.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            func_name = node.name
            cls_name = class_stack[-1] if class_stack else None
            docstring = ast.get_docstring(node)
            if docstring:
                comments.append({
                    "file_path": file_path,
                    "class_name": cls_name,
                    "function_name": func_name,
                    "comment": docstring
                })
    # fallback: also extract single-line comments
    single_re = SINGLE_COMMENT_REGEX["Python"]
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            current_func = None
            current_class = None
            for line in f:
                line_strip = line.strip()
                m = single_re.match(line_strip)
                if m:
                    comments.append({
                        "file_path": file_path,
                        "class_name": None,
                        "function_name": None,
                        "comment": m.group().strip()
                    })
    except:
        pass

    return comments

# ===============================
# Generic comment extraction (regex fallback for Java/JS/C++/Go)
# ===============================
def extract_comments_from_file(file_path, lang):
    if lang == "Python":
        return extract_python_comments(file_path)

    comments = []
    current_class = None
    current_func = None
    in_multiline = False
    multiline_buffer = []

    ml_start, ml_end = MULTILINE_REGEX[lang]
    ml_start_re = re.compile(re.escape(ml_start))
    ml_end_re = re.compile(re.escape(ml_end))
    single_re = SINGLE_COMMENT_REGEX[lang]

    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line_strip = line.strip()

                # Start multi-line
                if in_multiline:
                    multiline_buffer.append(line_strip)
                    if ml_end_re.search(line_strip):
                        comments.append({
                            "file_path": file_path,
                            "class_name": current_class,
                            "function_name": current_func,
                            "comment": "\n".join(multiline_buffer)
                        })
                        in_multiline = False
                        multiline_buffer = []
                    continue

                if ml_start_re.search(line_strip):
                    in_multiline = True
                    multiline_buffer.append(line_strip)
                    if ml_end_re.search(line_strip) and line_strip != ml_start:
                        comments.append({
                            "file_path": file_path,
                            "class_name": current_class,
                            "function_name": current_func,
                            "comment": "\n".join(multiline_buffer)
                        })
                        in_multiline = False
                        multiline_buffer = []
                    continue

                # Single-line comment
                m = single_re.match(line_strip)
                if m:
                    comments.append({
                        "file_path": file_path,
                        "class_name": current_class,
                        "function_name": current_func,
                        "comment": m.group().strip()
                    })

    except Exception as e:
        print(f"⚠ Could not read {file_path}: {e}")

    return comments

# ===============================
# Extract comments from dirs
# ===============================
def extract_comments_from_dir(repo_path, dirs, lang):
    all_comments = []
    for root, _, files in os.walk(repo_path):
        if any(d in root for d in dirs) or "" in dirs:
            for f in files:
                ext = os.path.splitext(f)[1]
                if ext in LANG_EXTENSIONS.get(lang, []):
                    file_path = os.path.join(root, f)
                    all_comments.extend(extract_comments_from_file(file_path, lang))
    return all_comments

# ===============================
# Process repo
# ===============================
def process_repo(repo_path, lang):
    source_dirs = LANG_SOURCE_DIRS.get(lang, [])
    test_dirs = LANG_TEST_DIRS.get(lang, [])

    source_comments = extract_comments_from_dir(repo_path, source_dirs, lang)
    test_comments = extract_comments_from_dir(repo_path, test_dirs, lang)

    for c in source_comments:
        c["type"] = "source"
    for c in test_comments:
        c["type"] = "test"

    return source_comments + test_comments

# ===============================
# Save JSON
# ===============================
def save_comments_json(repo_name, lang, comments, output_dir="comments_json"):
    os.makedirs(output_dir, exist_ok=True)
    repo_safe = repo_name.replace("/", "_")
    json_path = os.path.join(output_dir, f"{repo_safe}.json")
    data = {
        "repo_name": repo_name,
        "language": lang,
        "comments": comments
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

# ===============================
# Main Batch Processing
# ===============================
if __name__ == "__main__":
    df = pd.read_csv("repos_with_source.csv")

    for batch_start in range(0, len(df), BATCH_SIZE):
        batch = df.iloc[batch_start:batch_start+BATCH_SIZE]
        print(f"\n⏩ Processing batch {batch_start//BATCH_SIZE + 1}")

        for idx, row in batch.iterrows():
            repo_name = row["repo_full_name"]
            lang = row["language"]

            if lang not in LANGUAGES:
                print(f"[{idx+1}] Skipping {repo_name} → unsupported language: {lang}")
                continue

            repo_url = row["repo_url"]
            clone_path = os.path.join(CLONE_BASE, repo_name.replace("/", "_"))

            # Clone repo
            clone_repo_if_needed(repo_url, clone_path)

            # Extract comments
            comments = process_repo(clone_path, lang)
            print(f"{repo_name}: {len(comments)} comments extracted")

            # Save JSON immediately
            save_comments_json(repo_name, lang, comments)

            # Delete cloned repo to save disk
            subprocess.run(["rm", "-rf", clone_path])
