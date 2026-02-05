import requests
import os
import time
import json
import random
import pandas as pd
from dotenv import load_dotenv

# =========================
# Load tokens
# =========================
load_dotenv()

TOKENS = [
    os.getenv("token1"),
    os.getenv("token2"),
    os.getenv("token3")
]
TOKENS = [t for t in TOKENS if t]

if not TOKENS:
    raise ValueError("❌ No GitHub tokens found in .env")

GRAPHQL_URL = "https://api.github.com/graphql"
CSV_FILE = "repos_metadata.csv"

# =========================
# Experiment settings
# =========================
LANGUAGES = ["Python", "Java", "JavaScript", "C++", "Go"]
MAX_REPOS_PER_LANG = 400

SEARCH_QUERY_TEMPLATE = (
    "language:{lang} "
    "stars:>500 "
    "fork:false "
    "pushed:>2019-01-01"
)

# =========================
# GraphQL Query
# =========================
GRAPHQL_QUERY = """
query ($query: String!, $cursor: String) {
  search(query: $query, type: REPOSITORY, first: 100, after: $cursor) {
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      ... on Repository {
        nameWithOwner
        url
        sshUrl
        stargazerCount
        pushedAt
        isFork
        primaryLanguage {
          name
        }
        defaultBranchRef {
          name
        }
      }
    }
  }
}
"""

# =========================
# Helper functions
# =========================
def get_headers():
    return {
        "Authorization": f"Bearer {random.choice(TOKENS)}",
        "Content-Type": "application/json"
    }

def load_existing_urls():
    if os.path.exists(CSV_FILE):
        df = pd.read_csv(CSV_FILE)
        return set(df["repo_url"].tolist())
    return set()

def save_to_csv(rows):
    if not rows:
        return

    df_new = pd.DataFrame(rows)

    if os.path.exists(CSV_FILE):
        df_old = pd.read_csv(CSV_FILE)
        df = pd.concat([df_old, df_new], ignore_index=True)
        df.drop_duplicates(subset=["repo_url"], inplace=True)
    else:
        df = df_new

    df.to_csv(CSV_FILE, index=False)
    print(f"💾 Saved total {len(df)} repositories")

# =========================
# Main fetch logic
# =========================
def fetch_repos():
    existing_urls = load_existing_urls()

    for lang in LANGUAGES:
        print(f"\n🚀 Fetching {lang} repositories")

        collected = 0
        cursor = None
        search_query = SEARCH_QUERY_TEMPLATE.format(lang=lang)

        while collected < MAX_REPOS_PER_LANG:
            variables = {
                "query": search_query,
                "cursor": cursor
            }

            response = requests.post(
                GRAPHQL_URL,
                headers=get_headers(),
                json={"query": GRAPHQL_QUERY, "variables": variables}
            )

            # ---- HTTP-level errors ----
            if response.status_code == 403:
                print("⏳ Rate limit hit. Sleeping 60s")
                time.sleep(60)
                continue

            if response.status_code != 200:
                print("❌ HTTP error:", response.status_code)
                print(response.text)
                break

            resp_json = response.json()

            # ---- GraphQL-level errors ----
            if "errors" in resp_json:
                print("❌ GraphQL errors:")
                print(json.dumps(resp_json["errors"], indent=2))
                time.sleep(30)
                continue

            if "data" not in resp_json:
                print("❌ Unexpected response:")
                print(json.dumps(resp_json, indent=2))
                break

            search_data = resp_json["data"]["search"]
            nodes = search_data["nodes"]

            if not nodes:
                break

            rows = []

            for repo in nodes:
                repo_url = repo["url"] + ".git"

                if repo_url in existing_urls:
                    continue

                rows.append({
                    "repo_full_name": repo["nameWithOwner"],
                    "repo_url": repo_url,
                    "default_branch": (
                        repo["defaultBranchRef"]["name"]
                        if repo["defaultBranchRef"]
                        else "main"
                    ),
                    "language": (
                        repo["primaryLanguage"]["name"]
                        if repo["primaryLanguage"]
                        else None
                    ),
                    "stars": repo["stargazerCount"],
                    "pushed_at": repo["pushedAt"]
                })

                existing_urls.add(repo_url)
                collected += 1

                if collected >= MAX_REPOS_PER_LANG:
                    break

            save_to_csv(rows)
            print(f"  ✔ Collected {collected}/{MAX_REPOS_PER_LANG}")

            if not search_data["pageInfo"]["hasNextPage"]:
                break

            cursor = search_data["pageInfo"]["endCursor"]
            time.sleep(random.randint(2, 4))

    print("\n✅ GraphQL Phase-1 repository collection complete")

# =========================
if __name__ == "__main__":
    fetch_repos()
