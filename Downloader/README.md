# MorpheusAI Historical Data Engine

This directory contains a resilient, concurrent, and deployable engine for downloading 10 years of historical stock data for all tickers on the Indonesian Stock Exchange (IDX).

## Features

- **Resilient**: Can be stopped and restarted, resuming from where it left off.
- **Concurrent**: Downloads multiple stocks at once to speed up the process.
- **Stateful**: Tracks progress in a `download_progress.json` file.
- **Verification**: Automatically verifies data for completeness and quality.
- **Alerting**: Sends email notifications for successes, failures, and final completion.
- **Deployable**: Comes with a `Dockerfile` for easy deployment on any VPS.

## How to Use

### Prerequisites

- Docker installed on your machine or VPS.
- An email account (e.g., Gmail) to use for sending notifications.

### Configuration

1.  **Email Settings**:
    This engine uses environment variables for email configuration. You can set them when you run the Docker container. If you are using Gmail, you may need to create an "App Password".

    - `SMTP_SERVER`: The SMTP server of your email provider (e.g., `smtp.gmail.com`).
    - `SMTP_PORT`: The port for the SMTP server (e.g., `587` for TLS).
    - `SMTP_USER`: Your email address.
    - `SMTP_PASSWORD`: Your email password or App Password.
    - `EMAIL_FROM`: The email address the notifications will be sent from (usually the same as `SMTP_USER`).
    - `EMAIL_TO`: The email address where you want to receive notifications.

### Running the Engine with Docker

1.  **Build the Docker Image**:
    Open a terminal in this `Downloader` directory and run:
    ```bash
    docker build -t morpheusai-downloader .
    ```

2.  **Run the Docker Container**:
    After building the image, run the container with your email settings passed in as environment variables.

    ```bash
      docker run -d --name data-downloader \
        -e SMTP_SERVER="smtp.gmail.com" \
        -e SMTP_PORT="587" \
        -e SMTP_USER="your-email@gmail.com" \
        -e SMTP_PASSWORD="your-gmail-app-password" \
        -e EMAIL_FROM="your-email@gmail.com" \
        -e EMAIL_TO="your-email@gmail.com" \
        -v $(pwd)/data:/app/data \
        morpheusai-downloader
    ```

    - `-d`: Runs the container in detached mode (in the background).
    - `--name data-downloader`: Assigns a name to the container for easy management.
    - `-e`: Sets an environment variable.
    - `-v $(pwd)/data:/app/data`: This is important. It mounts the `data` directory from your host into the container. This ensures that the downloaded data and progress files are saved on your machine, not just inside the container.

### Managing the Container

-   **Check Logs**:
    To see the progress of the downloader, you can check its logs:
    ```bash
    docker logs -f data-downloader
    ```

-   **Stop the Container**:
    ```bash
    docker stop data-downloader
    ```

-   **Restart the Container**:
    If you stop the container, you can restart it, and it will automatically resume downloading where it left off:
    ```bash
    docker start data-downloader
    ```

-   **Remove the Container**:
    Once the download is complete and you no longer need the container, you can remove it:
    ```bash
    docker rm data-downloader
    ```

## Files

-   `comprehensive_idx_downloader.py`: The main Python script for the engine.
-   `Dockerfile`: For building the Docker image.
-   `requirements.txt`: Python dependencies.
-   `downloader.log`: Log file with detailed output of the engine's activity.
-   `download_progress.json`: The state file that tracks the download progress.
-   `final_report.json`: The final summary report generated upon completion.
