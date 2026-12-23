#!/usr/bin/env python3
"""Progress for DEIS"""

import os
import subprocess
import sys
import time
from datetime import UTC, datetime

from rich import print
from rich.console import Console
from rich.control import Control

max_length = 25


def check_output_contains(command: list[str], keyword: str) -> bool:
    try:
        result = subprocess.check_output(command).decode("utf-8")  # noqa: S603 - fixed argv, never user input
        return keyword in result
    except subprocess.CalledProcessError:
        return False


def print_status(text, status):
    colors = {
        "DONE": "green",
        "RUN SETUP": "red",
        "RUNNING": "yellow",
        "PENDING": "blue",
        "NO DOWNLOAD CONTAINER": "red",
        "NOT RUNNING": "red",
        "WAITING FOR FILES": "red",
        "FAILED": "red",
    }
    # Split the text at the ":" to keep the prefix in default terminal color.
    print(f"{text.ljust(max_length)}: [{colors[status]}]{status.ljust(max_length)}[/{colors[status]}]")


def main() -> None:
    # Create console instance and clear the terminal
    console = Console()
    console.clear()
    console.control(Control.show_cursor(show=False))

    try:
        while True:
            console.control(Control.home())

            print("DEIS - progress")
            print("###############")
            print("")
            print(datetime.now(tz=UTC).strftime("%c"))
            print("")

            # Checking Setup
            if check_output_contains(["docker", "volume", "ls"], "deis_elasticsearch"):
                print_status("Setup", "DONE")
            else:
                print_status("Setup", "RUN SETUP")
                sys.exit()

            # Adding URLS to download
            downloader_present = check_output_contains(["docker", "ps", "-a"], "deis-downloader")
            if downloader_present and not os.path.exists("status/added_urls"):
                print_status("Adding URLS to download", "RUNNING")
            elif not downloader_present and not os.path.exists("status/added_urls"):
                print_status("Adding URLS to download", "NO DOWNLOAD CONTAINER")
            else:
                print_status("Adding URLS to download", "DONE")

            # Crawling a directory-listing site (deis crawl-site), if one was
            # queued - only shown at all when urls/crawl_roots.txt exists, so a
            # run that never used crawl-site doesn't show an irrelevant stage.
            if os.path.exists("urls/crawl_roots.txt") and os.path.getsize("urls/crawl_roots.txt") > 0:
                if os.path.exists("status/crawl_done"):
                    print_status("Crawling site for file URLs", "DONE")
                else:
                    print_status("Crawling site for file URLs", "RUNNING")

            # Download
            if os.path.exists("status/download_failed"):
                print_status("Download", "FAILED")
            elif os.path.exists("status/downloaded"):
                print_status("Download", "DONE")
            elif os.path.exists("status/running"):
                print_status("Download", "RUNNING")
            else:
                print_status("Download", "NOT RUNNING")

            # Move files to ./files
            if os.path.exists("status/extract") and not os.path.exists("status/unpack"):
                print_status("Move files to files", "RUNNING")
            elif os.path.exists("status/unpack"):
                print_status("Move files to files", "DONE")
            else:
                print_status("Move files to files", "WAITING FOR FILES")

            # Extraction of files. "status/extracting" is a real liveness
            # signal, touched by unpack/start.sh right before it starts the
            # actual work - "status/unpack" alone only means "ready to
            # extract", not "the unpack container is currently up and working".
            if os.path.exists("status/extract_done"):
                print_status("Extraction of files", "DONE")
            elif os.path.exists("status/extracting"):
                print_status("Extraction of files", "RUNNING")
            elif os.path.exists("status/unpack"):
                print_status("Extraction of files", "PENDING")
            else:
                print_status("Extraction of files", "WAITING FOR FILES")

            # Ingest. Same pattern: "status/ingesting" is touched by
            # ingest/start.sh right before it execs ingest.py - "extract_done"
            # alone only means ingest is ready to run, not that the ingest
            # container has actually been started yet.
            if os.path.exists("status/ingest_done"):
                print_status("Ingest", "DONE")
            elif os.path.exists("status/ingesting"):
                print_status("Ingest", "RUNNING")
            elif os.path.exists("status/extract_done"):
                print_status("Ingest", "PENDING")
            else:
                print_status("Ingest", "WAITING FOR FILES")

            print("".ljust(max_length * 2))
            print("Information can be delayed up to 60 seconds. Press CTRL-C to exit.")
            print("".ljust(max_length * 2))
            print("Download status: http://127.0.0.1:8080/")
            print("Kibana: http://127.0.0.1:5601/")
            time.sleep(0.1)

    except KeyboardInterrupt:
        console.show_cursor(True)


if __name__ == "__main__":
    main()
