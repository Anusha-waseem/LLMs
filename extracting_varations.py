import time
import requests
import pandas as pd
import os
import json
from dotenv import load_dotenv
import random


load_dotenv()
GITHUB_TOKENS = [
    os.getenv("token1"),
    os.getenv("token2"),
    os.getenv("token3") 
]
GITHUB_TOKENS = [t for t in GITHUB_TOKENS if t]
if not GITHUB_TOKENS:
    raise ValueError("No GITHUB_TOKENs found in .env")

BASE_URL = "https://api.github.com/search/repositories"
CSV_FILE = "repos_metadata_with_variation.csv"
PROGRESS_FILE = "progress.json"
STAR_RANGES = [">50000", "20000..49999", "10000..19999", "5000..9999",
               "1000..4999", "500..999", "100..499", "50..99", "10..49", "1..9"]
LANGUAGES = ["Python", "Java", "C++", "JavaScript", "Go", "Ruby", "C#", "PHP", "Rust", "Kotlin", ""]
PUSHED_RANGES = ["2010-01-01..2014-12-31", "2015-01-01..2019-12-31",
                 "2020-01-01..2021-12-31", "2022-01-01..2023-12-31", "2024-01-01..2025-12-31"]
SIZE_RANGES = [">10", ">100", ">1000"]
FORK_FILTERS = ["fork:false", "fork:true"]


def load_existing_repos():
    if os.path.exists(CSV_FILE):
        df = pd.read_csv(CSV_FILE)
        return set(df["repo_url"].tolist())
    return set()

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r") as f:
            return json.load(f)
    return {"combination_index": 0, "page": 1}

def save_progress(combination_index, page):
    with open(PROGRESS_FILE, "w") as f:
        json.dump({"combination_index": combination_index, "page": page}, f)

def check_rate_limit(token):
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get("https://api.github.com/rate_limit", headers=headers)
    if r.status_code == 200:
        data = r.json()
        remaining = data["rate"]["remaining"]
        reset_time = data["rate"]["reset"]
        return remaining, reset_time
    return 0, int(time.time()) + 60

def wait_for_rate_limit(token):
    remaining, reset = check_rate_limit(token)
    if remaining < 10:
        wait_sec = max(reset - int(time.time()), 0) + 5
        print(f"Rate limit low ({remaining}). Waiting {wait_sec}s...")
        time.sleep(wait_sec)

def save_repos_csv(new_repos):
    if not new_repos:
        return
    if os.path.exists(CSV_FILE):
        df_existing = pd.read_csv(CSV_FILE)
    else:
        df_existing = pd.DataFrame()

    rows = []
    for r in new_repos:
        rows.append({
            "repo_full_name": r.get("full_name"),
            "repo_url": r.get("clone_url"),
            "default_branch": r.get("default_branch"),
            "language": r.get("language"),
            "stars": r.get("stargazers_count"),
            "size_kb": r.get("size"),
            "fork": r.get("fork"),
            "pushed_at": r.get("pushed_at")
        })

    df_new = pd.DataFrame(rows)
    df_combined = pd.concat([df_existing, df_new], ignore_index=True)
    df_combined.drop_duplicates(subset=["repo_url"], inplace=True)
    df_combined.to_csv(CSV_FILE, index=False)
    print(f"Saved {len(df_new)} new repos. Total now: {len(df_combined)}")



def fetch_repos():
    existing_urls = load_existing_repos()
    progress = load_progress()
    all_repos = []

    total_combinations = len(LANGUAGES) * len(STAR_RANGES) * len(PUSHED_RANGES) * len(SIZE_RANGES) * len(FORK_FILTERS)
    combination_index = progress["combination_index"]

    for li, language in enumerate(LANGUAGES):
        for si, star_range in enumerate(STAR_RANGES):
            for pi, pushed in enumerate(PUSHED_RANGES):
                for zi, size in enumerate(SIZE_RANGES):
                    for fi, fork_filter in enumerate(FORK_FILTERS):

                        if combination_index < progress["combination_index"]:
                            combination_index += 1
                            continue  # skip already processed

                        query = f"stars:{star_range} pushed:{pushed} size:{size} {fork_filter}"
                        if language:
                            query += f" language:{language}"

                        print(f"\n[{combination_index+1}/{total_combinations}] Fetching: {query}")

                        for page in range(progress.get("page", 1), 11):
                            token = random.choice(GITHUB_TOKENS)
                            wait_for_rate_limit(token)
                            headers = {"Authorization": f"Bearer {token}"}

                            params = {"q": query, "sort": "stars", "order": "desc", "per_page": 100, "page": page}
                            response = requests.get(BASE_URL, headers=headers, params=params)

                            if response.status_code == 403:
                                print(f"Rate limit hit. Sleeping 60s and retrying page {page}...")
                                time.sleep(60)
                                continue
                            elif response.status_code != 200:
                                print(f"Failed: {response.status_code} {response.text}")
                                break

                            items = response.json().get("items", [])
                            new_items = [r for r in items if r.get("clone_url") not in existing_urls]

                            if not new_items:
                                print(f"  Page {page}: 0 new repos. Skipping remaining pages for this combination.")
                                break

                            all_repos.extend(new_items)
                            existing_urls.update([r.get("clone_url") for r in new_items])
                            print(f"  Page {page}: {len(new_items)} new repos")

                            save_repos_csv(new_items)
                            save_progress(combination_index, page+1)
                            time.sleep(random.randint(10, 20))  # dynamic sleep

                        combination_index += 1
                        progress["page"] = 1
                        save_progress(combination_index, 1)

    print("✅ Fetching complete.")

if __name__ == "__main__":
    fetch_repos()
