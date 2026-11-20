"""Creates off-site storage end to end with an OVHcloud account Orbit already has, and makes it Orbit's storage target:

    python manage.py create_object_storage --account 1 --region BHS

1. a Public Cloud user with the object-storage operator role, and its S3 key pair (OVH API);
2. a private bucket at that site (S3 API);
3. the write / read / delete check every storage target passes;
4. the StorageTarget (keys encrypted), which becomes the destination of every backup policy that had none and the
   home of reference data.

Object storage is billed by OVHcloud per GB stored (and egress); the bucket starts empty.
"""

import secrets
import time

from botocore.exceptions import ClientError
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.audit.journal import record
from apps.backups import services
from apps.backups.models import BackupPolicy, StorageTarget
from apps.providers.models import CloudAccount


class Command(BaseCommand):
    help = "Create an OVHcloud Object Storage bucket + S3 keys and register it as Orbit's storage."

    def add_arguments(self, parser):
        parser.add_argument("--account", type=int, required=True, help="Orbit cloud account id (an OVHcloud one).")
        parser.add_argument("--region", default="BHS", help="OVH site: BHS (Beauharnois), TOR… Default BHS.")
        parser.add_argument("--bucket", default="", help="Bucket name (default orbit-<random>).")

    def handle(self, *args, account, region, bucket, **options):
        acct = CloudAccount.objects.filter(pk=account, kind="ovh").first()
        if acct is None:
            raise CommandError(f"No OVHcloud account #{account} in Orbit.")
        driver = acct.driver()
        endpoint, s3_region = driver.s3_endpoint(region)
        bucket = bucket or f"orbit-{secrets.token_hex(5)}"
        self.stdout.write(f"Creating an S3 user on {acct.name} (project {driver.project})…")
        keys = driver.create_s3_credentials(f"Orbit storage {bucket}")
        target = StorageTarget(name=f"OVHcloud Object Storage {s3_region.upper()}", provider="ovh", endpoint_url=endpoint,
                               region=s3_region, bucket=bucket, prefix="orbit", access_key=keys["access_key"], secret_key=keys["secret_key"])
        client = services.s3_client(target)
        self.stdout.write(f"Creating private bucket {bucket} at {endpoint}…")
        for attempt in range(10):  # a brand-new key takes a few seconds to be accepted everywhere
            try:
                client.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": s3_region})
                break
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in ("BucketAlreadyOwnedByYou",):
                    break
                if code in ("InvalidAccessKeyId", "SignatureDoesNotMatch", "AccessDenied") and attempt < 9:
                    time.sleep(6)
                    continue
                raise CommandError(f"Could not create the bucket: {exc}") from exc
        services.verify_target(target)
        target.verified_at = timezone.now()
        target.save()
        attached = BackupPolicy.objects.filter(target__isnull=True).update(target=target)
        record("storage.added", f"Orbit created {target.name} (bucket {bucket}) with {acct.name}" + (f", now used by {attached} environment(s)" if attached else ""),
               target=target, level="success")
        self.stdout.write(self.style.SUCCESS(f"Storage target #{target.pk} ready: s3://{bucket} ({endpoint}); {attached} backup polic(ies) attached."))
