#!/usr/bin/env python3
import argparse
import json
import logging
import os
import platform
import shutil
import socket
from datetime import datetime, timezone
from pathlib import Path

import psutil


def collect_metrics():
    disk = shutil.disk_usage("/")
    memory = psutil.virtual_memory()
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "cpu_percent": psutil.cpu_percent(interval=1),
        "memory_percent": memory.percent,
        "disk_percent": disk.used / disk.total * 100,
        "disk_free_gb": disk.free / (1024 ** 3),
    }


def configure_logging(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(path), logging.StreamHandler()],
    )


def evaluate(metrics, args):
    alerts = []
    for key, threshold, label in [
        ("cpu_percent", args.cpu_threshold, "CPU"),
        ("memory_percent", args.memory_threshold, "Memory"),
        ("disk_percent", args.disk_threshold, "Disk"),
    ]:
        if metrics[key] >= threshold:
            alerts.append(f"{label} usage is {metrics[key]:.1f}% (threshold {threshold:.1f}%)")
    return alerts


def publish_cloudwatch(metrics, region):
    # Uses the AWS credential chain; never hard-code access keys.
    import boto3
    client = boto3.client("cloudwatch", region_name=region)
    client.put_metric_data(
        Namespace="Fresher/LinuxMonitor",
        MetricData=[
            {
                "MetricName": metric,
                "Value": metrics[key],
                "Unit": "Percent",
                "Dimensions": [{"Name": "Host", "Value": metrics["hostname"]}],
            }
            for metric, key in [
                ("CPUUtilization", "cpu_percent"),
                ("MemoryUtilization", "memory_percent"),
                ("DiskUtilization", "disk_percent"),
            ]
        ],
    )


def main():
    parser = argparse.ArgumentParser(description="Linux system health monitor")
    parser.add_argument("--cpu-threshold", type=float, default=80)
    parser.add_argument("--memory-threshold", type=float, default=80)
    parser.add_argument("--disk-threshold", type=float, default=85)
    parser.add_argument("--log-file", default="logs/monitor.log")
    parser.add_argument("--report-file", default="reports/latest.json")
    parser.add_argument("--cloudwatch", action="store_true")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "ap-south-1"))
    args = parser.parse_args()

    configure_logging(args.log_file)
    metrics = collect_metrics()
    alerts = evaluate(metrics, args)
    report = {"metrics": metrics, "alerts": alerts}
    report_path = Path(args.report_file)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    logging.info("Metrics: %s", json.dumps(metrics))
    for alert in alerts:
        logging.warning(alert)
    if not alerts:
        logging.info("All monitored values are below configured thresholds.")

    if args.cloudwatch:
        try:
            publish_cloudwatch(metrics, args.region)
            logging.info("Published metrics to CloudWatch.")
        except Exception:
            logging.exception("CloudWatch publishing failed; local report is still available.")
            raise


if __name__ == "__main__":
    main()
