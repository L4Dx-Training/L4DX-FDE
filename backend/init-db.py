import bcrypt
from botocore.exceptions import ClientError
from database import dynamodb, TABLE_NAME, get_table

try:
    dynamodb.create_table(
        TableName=TABLE_NAME,
        KeySchema=[{"AttributeName": "email", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "email", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST"
    )
    print(f"Created table: {TABLE_NAME}")
except ClientError as error:
    if error.response["Error"]["Code"] != "ResourceInUseException":
        raise
    print(f"Table already exists: {TABLE_NAME}")

dynamodb.meta.client.get_waiter("table_exists").wait(TableName=TABLE_NAME)
table = get_table()
demo_users = [
    {"email": "rahul@example.com", "name": "Rahul Nair", "password": "Student@123"},
    {"email": "anita@example.com", "name": "Anita Menon", "password": "Student@123"}
]
for user in demo_users:
    password_hash = bcrypt.hashpw(user["password"].encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    table.put_item(Item={"email": user["email"], "name": user["name"], "password_hash": password_hash})
    print(f"Seeded: {user['email']}")
print("Database initialization and seeding completed.")
