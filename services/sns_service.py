class SNSService:
    def __init__(self, config):
        self.enabled = bool(config.get("ENABLE_AWS"))
        self.topic_arn = config.get("SNS_TOPIC_ARN")
        self.region = config.get("AWS_REGION", "ap-south-1")
        self.client = None
        if self.enabled:
            try:
                import boto3
                self.client = boto3.client("sns", region_name=self.region)
            except Exception:
                self.client = None

    def publish(self, subject, message):
        if not self.client or not self.topic_arn:
            return False
        try:
            self.client.publish(
                TopicArn=self.topic_arn,
                Subject=subject[:100],
                Message=message,
            )
            return True
        except Exception:
            return False
