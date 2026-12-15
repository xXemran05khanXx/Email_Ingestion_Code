
"""
Application entry point.

Starts and manages the Outlook email ingestion scheduler.

Responsibilities:
    - Initialize application logging.
    - Load configuration from the project-root .env file.
    - Start the scheduler loop.
    - Execute the Outlook ingestion pipeline at fixed intervals.
    - Handle unexpected pipeline failures without terminating the scheduler.
    - Calculate the remaining delay before the next execution.

This module controls the application's execution lifecycle.
"""

import logging
import time

# Application configuration and shared utilities.
from helpers.config import load_settings
from helpers.utils import setup_logging

# Main email ingestion pipeline.
from helpers.pipeline import run_once

# Create a logger specifically for the application entry point.
log = logging.getLogger("main")

def main():
    """
    Initialize and run the Outlook email scheduler.

    Execution flow:
        1. Configure application logging.
        2. Load and validate environment configuration.
        3. Log scheduler startup information.
        4. Execute the ingestion pipeline.
        5. Handle pipeline-level exceptions.
        6. Calculate the remaining interval.
        7. Wait before starting the next execution.

    The scheduler continues running until the application
    is manually stopped or the process is terminated.
    """

    # Initialize centralized logging configuration.
    # All application modules will use the configured log format.
    setup_logging()

    # Load application settings from the project-root .env file.
    # This also validates required MongoDB and MinIO configuration.
    settings = load_settings()

    # Log scheduler startup information and configured execution interval.
    log.info(
        "Outlook Mail Scheduler Started | interval: %ss",
        settings.interval_seconds
    )

    # Continuous scheduler loop.
    # Each iteration represents one complete ingestion cycle.
    while True:

        # Record the start time of the current execution.
        # Used to calculate how much time remains before the next run.
        start = time.monotonic()

        try:
            # Execute one complete Outlook email ingestion cycle.
            # This includes reading emails, synchronizing MongoDB records,
            # and uploading new attachments to MinIO.
            run_once(settings)

        except Exception as error:
            # Handle unexpected pipeline-level failures.
            # The scheduler remains active and attempts another run
            # after the configured interval.
            log.error("Mail reader failed: %s", error)

        # Calculate the remaining time before the next execution.
        #
        # Example:
        # Configured interval = 60 seconds
        # Current execution   = 15 seconds
        # Remaining sleep     = 45 seconds
        #
        # max(0, ...) ensures the scheduler never sleeps for a
        # negative duration if execution exceeds the configured interval.
        sleep_time = max(
            0,
            settings.interval_seconds - (time.monotonic() - start)
        )

        # Log the delay before the next ingestion cycle.
        log.info("Next run in %.1f seconds.", sleep_time)

        # Pause execution until the next scheduled cycle.
        time.sleep(sleep_time)

# Execute the scheduler only when this file is run directly.
# Importing this module from another Python file will not
# automatically start the scheduler.
if __name__ == "__main__":
    main()