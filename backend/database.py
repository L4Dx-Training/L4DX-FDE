import os
import boto3

DYNAMODB_ENDPOINT = os.getenv("DYNAMODB_ENDPOINT", "http://127.0.0.1:8000")
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
dynamodb = boto3.resource(
    "dynamodb", endpoint_url=DYNAMODB_ENDPOINT, region_name=AWS_REGION,
    aws_access_key_id="local", aws_secret_access_key="local"
)
TABLE_NAME = "Students"

def get_table():
    return dynamodb.Table(TABLE_NAME)

def get_student(email):
    response = get_table().get_item(Key={"email": email.lower().strip()})
    return response.get("Item")
