
import os
import json
import logging
import smtplib
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from email.mime.text import MIMEText
import requests
from bs4 import BeautifulSoup
import yfinance as yf
import pandas as pd

import subprocess
import sys

def install_dependencies():
    """Installs required packages from requirements.txt."""
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        logging.info("Successfully installed dependencies.")
    except subprocess.CalledProcessError as e:
        logging.error(f"Failed to install dependencies: {e}")
        sys.exit(1)

# --- Configuration ---
LOG_FILE = 'downloader.log'
PROGRESS_FILE = 'download_progress.json'
FINAL_REPORT_FILE = 'final_report.json'
RAW_DATA_DIR = os.path.join('..', 'data', 'historical', 'raw')
PROCESSED_DATA_DIR = os.path.join('..', 'data', 'historical', 'processed')
MAX_WORKERS = 10
DOWNLOAD_RETRIES = 3
RETRY_DELAY_SECONDS = 5
YEARS_OF_DATA = 10

# --- Email Configuration (to be loaded from .env file) ---
SMTP_SERVER = os.getenv('SMTP_SERVER', 'smtp.example.com')
SMTP_PORT = int(os.getenv('SMTP_PORT', 587))
SMTP_USER = os.getenv('SMTP_USER', 'user@example.com')
SMTP_PASSWORD = os.getenv('SMTP_PASSWORD', 'password')
EMAIL_FROM = os.getenv('EMAIL_FROM', 'downloader@morpheusai.com')
EMAIL_TO = os.getenv('EMAIL_TO', 'user@example.com')

# --- Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)

class DownloaderEngine:
    def __init__(self):
        self.start_time = time.time()
        self.ensure_directories_exist()
        self.progress = self.load_progress()

    def ensure_directories_exist(self):
        """Creates necessary directories if they don't exist."""
        os.makedirs(RAW_DATA_DIR, exist_ok=True)
        os.makedirs(PROCESSED_DATA_DIR, exist_ok=True)
        logging.info(f"Ensured data directories exist: {RAW_DATA_DIR}, {PROCESSED_DATA_DIR}")

    def load_progress(self):
        """Loads the download progress from the state file."""
        if os.path.exists(PROGRESS_FILE):
            with open(PROGRESS_FILE, 'r') as f:
                logging.info(f"Loading existing progress from {PROGRESS_FILE}")
                return json.load(f)
        logging.info("No progress file found. Starting fresh.")
        return {}

    def save_progress(self):
        """Saves the current download progress to the state file."""
        with open(PROGRESS_FILE, 'w') as f:
            json.dump(self.progress, f, indent=4)

    def send_email(self, subject, body):
        """Sends an email notification."""
        if not all([SMTP_SERVER, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, EMAIL_FROM, EMAIL_TO]):
            logging.warning("Email configuration is incomplete. Skipping email notification.")
            return
        try:
            msg = MIMEText(body)
            msg['Subject'] = subject
            msg['From'] = EMAIL_FROM
            msg['To'] = EMAIL_TO

            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
                server.starttls()
                server.login(SMTP_USER, SMTP_PASSWORD)
                server.sendmail(EMAIL_FROM, [EMAIL_TO], msg.as_string())
            logging.info(f"Email sent to {EMAIL_TO}: '{subject}'")
        except Exception as e:
            logging.error(f"Failed to send email: {e}")

    def get_all_tickers(self):
        """
        Fetches the list of all stock tickers from the IDX website.
        """
        logging.info("Fetching all IDX stock tickers...")
        # This is an example URL, a real implementation might need a more stable source
        url = 'https://www.idx.co.id/primary/StockData/GetSecuritiesStock'
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.36'
        }
        try:
            response = requests.get(url, headers=headers)
            response.raise_for_status()
            data = response.json()
            tickers = [f"{item['Code']}.JK" for item in data['Results']]
            logging.info(f"Found {len(tickers)} tickers.")
            return tickers
        except Exception as e:
            logging.error(f"Failed to fetch tickers: {e}")
            # Fallback to a placeholder list
            return ['BBCA.JK', 'BBRI.JK', 'TLKM.JK', 'ASII.JK', 'GOTO.JK', 'BMRI.JK', 'UNVR.JK', 'ICBP.JK', 'ADRO.JK', 'PTBA.JK']

    def download_stock_data(self, ticker):
        """
        Downloads historical data for a single stock using yfinance.
        """
        logging.info(f"[{ticker}] Downloading historical data...")
        end_date = datetime.now()
        start_date = end_date - timedelta(days=YEARS_OF_DATA * 365)
        
        data = yf.download(ticker, start=start_date, end=end_date, progress=False)
        
        if data.empty:
            raise ValueError("No data received from yfinance API")
            
        output_path = os.path.join(RAW_DATA_DIR, f"{ticker}.csv")
        data.to_csv(output_path)
        
        return output_path

    def verify_data(self, ticker, file_path):
        """
        Verifies the integrity of the downloaded data.
        Checks for NaNs, outliers, and data completeness.
        """
        logging.info(f"[{ticker}] Verifying data at {file_path}...")
        
        try:
            df = pd.read_csv(file_path)
            
            if df.isnull().values.any():
                return False, "Data contains missing values (NaNs)."
            
            # Assuming ~252 trading days/year, check for 80% completeness
            expected_rows = YEARS_OF_DATA * 252 * 0.8
            if len(df) < expected_rows:
                return False, f"Data is incomplete. Expected at least ~{int(expected_rows)} rows, but got {len(df)}."

            # Basic outlier check on daily returns
            df['Daily_Return'] = df['Close'].pct_change()
            if (df['Daily_Return'].abs() > 0.5).any(): # If any daily change is > 50%
                logging.warning(f"[{ticker}] Potential outlier detected with daily return > 50%. Manual check recommended.")

            return True, "Data verified successfully."
        except Exception as e:
            return False, f"Verification failed due to an error: {e}"

    def process_ticker(self, ticker):
        """The complete workflow for downloading and verifying a single stock."""
        if self.progress.get(ticker, {}).get('status') == 'verified':
            logging.info(f"[{ticker}] Already processed. Skipping.")
            return ticker, 'skipped'

        for attempt in range(DOWNLOAD_RETRIES):
            try:
                file_path = self.download_stock_data(ticker)
                
                is_valid, reason = self.verify_data(ticker, file_path)
                if not is_valid:
                    raise ValueError(f"Verification failed: {reason}")

                self.progress[ticker] = {'status': 'verified', 'timestamp': datetime.now().isoformat(), 'file_path': file_path}
                self.save_progress()
                
                subject = f"Successfully downloaded and verified: {ticker}"
                body = f"The historical data for {ticker} has been successfully downloaded, verified, and saved to {file_path}."
                self.send_email(subject, body)
                
                return ticker, 'success'

            except Exception as e:
                logging.error(f"[{ticker}] Attempt {attempt + 1}/{DOWNLOAD_RETRIES} failed: {e}")
                if attempt < DOWNLOAD_RETRIES - 1:
                    time.sleep(RETRY_DELAY_SECONDS)
                else:
                    self.progress[ticker] = {'status': 'failed', 'timestamp': datetime.now().isoformat(), 'error': str(e)}
                    self.save_progress()
                    
                    subject = f"Failed to download: {ticker}"
                    body = f"Failed to download and verify data for {ticker} after {DOWNLOAD_RETRIES} attempts.\nError: {e}"
                    self.send_email(subject, body)
                    
                    return ticker, 'failed'

    def generate_final_report(self):
        """Generates a final report of the download process."""
        end_time = time.time()
        total_duration = timedelta(seconds=end_time - self.start_time)
        
        successful_downloads = [t for t, p in self.progress.items() if p['status'] == 'verified']
        failed_downloads = [t for t, p in self.progress.items() if p['status'] == 'failed']
        
        report = {
            "start_time": datetime.fromtimestamp(self.start_time).isoformat(),
            "end_time": datetime.fromtimestamp(end_time).isoformat(),
            "total_duration": str(total_duration),
            "total_tickers_processed": len(self.progress),
            "successful_downloads": len(successful_downloads),
            "failed_downloads": len(failed_downloads),
            "tickers_successful": successful_downloads,
            "tickers_failed_details": {t: p.get('error', 'Unknown') for t, p in self.progress.items() if p['status'] == 'failed'}
        }
        
        with open(FINAL_REPORT_FILE, 'w') as f:
            json.dump(report, f, indent=4)
            
        logging.info(f"Final report generated at {FINAL_REPORT_FILE}")
        return report

    def run(self):
        """Main execution function for the downloader engine."""
        logging.info("Starting the MorpheusAI Historical Data Engine.")
        tickers = self.get_all_tickers()
        
        # Initialize progress for tickers that haven't been seen before
        for ticker in tickers:
            if ticker not in self.progress:
                self.progress[ticker] = {'status': 'pending'}
        self.save_progress()

        pending_tickers = [t for t in tickers if self.progress.get(t, {}).get('status') != 'verified']
        
        if not pending_tickers:
            logging.info("All tickers have already been successfully processed.")
        else:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                futures = {executor.submit(self.process_ticker, ticker): ticker for ticker in pending_tickers}
                
                for future in as_completed(futures):
                    ticker = futures[future]
                    try:
                        result, status = future.result()
                        logging.info(f"Completed processing for {result} with status: {status}")
                    except Exception as e:
                        logging.error(f"An unexpected error occurred for ticker {ticker}: {e}")

        logging.info("All tickers have been processed. Generating final report.")
        final_report = self.generate_final_report()
        
        subject = "MorpheusAI Data Download Complete"
        body = f"The historical data download and verification process is complete.\n\n"
        body += json.dumps(final_report, indent=2)
        self.send_email(subject, body)
        
        logging.info("Engine run finished.")

if __name__ == "__main__":
    install_dependencies()
    engine = DownloaderEngine()
    engine.run()
