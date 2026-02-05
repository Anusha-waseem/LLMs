import aiohttp
import asyncio
import pandas as pd
import os
import random
import time
from dotenv import load_dotenv
from aiohttp import ClientSession, ClientTimeout
from tqdm.asyncio import tqdm_asyncio

load_dotenv()
GITHUB_TOKENS = [os.getenv("token1"), os.getenv("token2"), os.getenv("token3")]
GITHUB_TOKENS = [t for t in GITHUB_TOKENS if t]
if not GITHUB_TOKENS:
    raise ValueError("No GITHUB_TOKENs found in .env")

CSV_INPUT = "repos_metadata_with_variation.csv"
CSV_OUTPUT = "repos_structure.csv"
MAX_CONCURRENT_REPOS = 20  # increase since each repo is 1 request now

def get_token():
    return random.choice(GITHUB_TOKENS)

def is_test_file(file_name, path):
    return file_name.startswith("test_") or file_name.endswith("_test.py") or "tests/" in path

def is_source_file(file_name):
    return file_name.endswith(".py")

async def github_api_get(session: ClientSession, url):
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}

    for attempt in range(3):
        async with session.get(url, headers=headers) as response:
            if response.status == 403:
                reset_time = int(response.headers.get("X-RateLimit-Reset", time.time() + 60))
                wait_sec = max(reset_time - int(time.time()), 5)
                print(f"Rate limit hit. Sleeping {wait_sec}s...")
                await asyncio.sleep(wait_sec)
                continue
            elif response.status != 200:
                print(f"Failed {response.status}: {url}")
                return None
            return await response.json()
    return None

async def analyze_repo(session: ClientSession, repo_url, default_branch):
    owner_repo = "/".join(repo_url.rstrip(".git").split("/")[-2:])
    url = f"https://api.github.com/repos/{owner_repo}/git/trees/{default_branch}?recursive=1"
    
    data = await github_api_get(session, url)
    if not data or "tree" not in data:
        return 0, 0

    num_source = 0
    num_test = 0
    for file in data["tree"]:
        path = file["path"]
        if is_source_file(path):
            if is_test_file(path, path):
                num_test += 1
            else:
                num_source += 1
    return num_source, num_test

async def process_repo(session: ClientSession, row):
    try:
        num_source, num_test = await analyze_repo(session, row["repo_url"], row["default_branch"])
        return {
            "repo_full_name": row["repo_full_name"],
            "repo_url": row["repo_url"],
            "language": row["language"],
            "num_source_files": num_source,
            "num_test_files": num_test,
            "has_tests": num_test > 0
        }
    except Exception as e:
        print(f"Error on {row['repo_full_name']}: {e}")
        return None

async def process_all_repos():
    df = pd.read_csv(CSV_INPUT)
    results = []

    timeout = ClientTimeout(total=600)
    connector = aiohttp.TCPConnector(limit_per_host=MAX_CONCURRENT_REPOS)

    async with ClientSession(timeout=timeout, connector=connector) as session:
        for idx in range(0, len(df), MAX_CONCURRENT_REPOS):
            batch = df.iloc[idx:idx + MAX_CONCURRENT_REPOS]
            tasks = [process_repo(session, row) for _, row in batch.iterrows()]
            batch_results = await tqdm_asyncio.gather(*tasks)
            results.extend([r for r in batch_results if r])

            # Save progress after each batch
            pd.DataFrame(results).to_csv(CSV_OUTPUT, index=False)

    print(f"✅ Done. Saved to {CSV_OUTPUT}")

if __name__ == "__main__":
    asyncio.run(process_all_repos())
