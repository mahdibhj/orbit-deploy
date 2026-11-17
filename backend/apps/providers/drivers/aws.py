"""Amazon EC2. An IAM user with programmatic access and the AmazonEC2FullAccess + AmazonSSMReadOnlyAccess policies.

Each machine gets an Elastic IP (its address survives the stop/start a resize needs) and its own security group
opening 22, 80 and 443. Prices are on-demand Linux in us-east-1 and shown as estimates: AWS prices vary by region."""

from .base import Driver, MachineState, ProviderError, Region, Size, tier_sizes

REGIONS = [
    ("ca-central-1", "Canada Central", "Montreal", "CA"),
    ("ca-west-1", "Canada West", "Calgary", "CA"),
    ("us-east-1", "US East", "N. Virginia", "US"),
    ("us-east-2", "US East", "Ohio", "US"),
    ("us-west-1", "US West", "N. California", "US"),
    ("us-west-2", "US West", "Oregon", "US"),
    ("sa-east-1", "South America", "Sao Paulo", "BR"),
    ("ap-northeast-1", "Asia Pacific", "Tokyo", "JP"),
]

# (type, vCPU, GB RAM, USD/hour) - on-demand Linux, us-east-1.
INSTANCE_TYPES = [
    ("t3.small", 2, 2, 0.0208, "x86"),
    ("t3.medium", 2, 4, 0.0416, "x86"),
    ("t3.large", 2, 8, 0.0832, "x86"),
    ("t3.xlarge", 4, 16, 0.1664, "x86"),
    ("m6i.large", 2, 8, 0.096, "x86"),
    ("m6i.xlarge", 4, 16, 0.192, "x86"),
    ("c6i.large", 2, 4, 0.085, "x86"),
    ("c6i.xlarge", 4, 8, 0.17, "x86"),
    ("t4g.small", 2, 2, 0.0168, "arm"),
    ("t4g.medium", 2, 4, 0.0336, "arm"),
    ("t4g.large", 2, 8, 0.0672, "arm"),
]
ROOT_VOLUME_GB = 40
EBS_GP3_PER_GB_MONTH = 0.08
UBUNTU_AMI_PARAMETER = "/aws/service/canonical/ubuntu/server/24.04/stable/current/{arch}/hvm/ebs-gp3/ami-id"

STATUS = {"pending": "provisioning", "running": "running", "stopping": "off", "stopped": "off", "shutting-down": "off"}


class AWSDriver(Driver):
    kind = "aws"

    def _client(self, service, region="us-east-1"):
        import boto3

        key = self.credentials.get("access_key_id", "")
        secret = self.credentials.get("secret_access_key", "")
        if not key or not secret:
            raise ProviderError("AWS needs an access key ID and a secret access key.")
        return boto3.client(service, region_name=region, aws_access_key_id=key, aws_secret_access_key=secret)

    def _call(self, fn, *args, **kwargs):
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return fn(*args, **kwargs)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            message = exc.response.get("Error", {}).get("Message", str(exc))
            if code in {"AuthFailure", "InvalidClientTokenId", "SignatureDoesNotMatch", "UnrecognizedClientException"}:
                raise ProviderError("AWS refused these credentials. Check the access key ID and secret.") from exc
            if code in {"UnauthorizedOperation", "AccessDenied", "AccessDeniedException"}:
                raise ProviderError(f"AWS: this IAM user is not allowed to do that ({message}).") from exc
            raise ProviderError(f"AWS: {message}") from exc
        except BotoCoreError as exc:
            raise ProviderError(f"Could not reach AWS: {exc}") from exc

    def verify(self):
        identity = self._call(self._client("sts").get_caller_identity)
        return identity.get("Arn", "AWS account")

    def regions(self):
        return [Region(id=r, name=f"{n} ({c})", city=c, country=cc) for r, n, c, cc in REGIONS]

    def sizes(self, region=None):
        disk = round(ROOT_VOLUME_GB * EBS_GP3_PER_GB_MONTH, 2)
        sizes = [
            Size(
                id=t,
                name=t,
                vcpus=v,
                memory_gb=m,
                disk_gb=ROOT_VOLUME_GB,
                price_monthly=round(h * 730 + disk, 2),
                price_hourly=h,
                arch=arch,
                note=f"≈ estimate, incl. {ROOT_VOLUME_GB} GB disk",
            )
            for t, v, m, h, arch in INSTANCE_TYPES
        ]
        return tier_sizes(sizes)

    def ensure_ssh_key(self, name, public_key, region=None):
        ec2 = self._client("ec2", region or "us-east-1")
        # Key pairs are per region: the same name is imported once in each region a machine is created in.
        existing = self._call(ec2.describe_key_pairs, Filters=[{"Name": "key-name", "Values": [name]}])["KeyPairs"]
        if not existing:
            self._call(ec2.import_key_pair, KeyName=name, PublicKeyMaterial=public_key.encode())
        return name

    def create_machine(self, *, name, region, size, ssh_key_id, user_data, public_key=""):
        ec2 = self._client("ec2", region)
        if public_key:
            self.ensure_ssh_key(ssh_key_id, public_key, region)
        arch = "arm64" if size.startswith(("t4g", "m7g", "c7g")) else "amd64"
        ami = self._call(self._client("ssm", region).get_parameter, Name=UBUNTU_AMI_PARAMETER.format(arch=arch))["Parameter"]["Value"]
        vpc = self._call(ec2.describe_vpcs, Filters=[{"Name": "isDefault", "Values": ["true"]}])["Vpcs"]
        if not vpc:
            raise ProviderError(f"No default VPC in {region}. Create one in the VPC console (Actions > Create default VPC).")
        group = self._call(
            ec2.create_security_group, GroupName=f"orbit-{name}", Description=f"Orbit: {name}", VpcId=vpc[0]["VpcId"]
        )["GroupId"]
        self._call(
            ec2.authorize_security_group_ingress,
            GroupId=group,
            IpPermissions=[
                {"IpProtocol": "tcp", "FromPort": p, "ToPort": p, "IpRanges": [{"CidrIp": "0.0.0.0/0"}], "Ipv6Ranges": [{"CidrIpv6": "::/0"}]}
                for p in (22, 80, 443)
            ],
        )
        reservation = self._call(
            ec2.run_instances,
            ImageId=ami,
            InstanceType=size,
            KeyName=ssh_key_id,
            MinCount=1,
            MaxCount=1,
            SecurityGroupIds=[group],
            UserData=user_data,
            BlockDeviceMappings=[{"DeviceName": "/dev/sda1", "Ebs": {"VolumeSize": ROOT_VOLUME_GB, "VolumeType": "gp3"}}],
            TagSpecifications=[{"ResourceType": "instance", "Tags": [{"Key": "Name", "Value": name}, {"Key": "managed-by", "Value": "orbit"}]}],
        )
        instance = reservation["Instances"][0]
        return MachineState(id=instance["InstanceId"], status="provisioning", meta={"region": region, "security_group": group})

    def get_machine(self, machine_id, meta=None):
        meta = dict(meta or {})
        ec2 = self._client("ec2", meta.get("region", "us-east-1"))
        found = self._call(ec2.describe_instances, InstanceIds=[machine_id])["Reservations"]
        if not found:
            raise ProviderError("AWS does not know this instance any more.")
        instance = found[0]["Instances"][0]
        status = STATUS.get(instance["State"]["Name"], "unknown")
        # A stable address: allocate an Elastic IP once, as soon as the instance runs.
        if status == "running" and not meta.get("allocation_id"):
            allocation = self._call(ec2.allocate_address, Domain="vpc")
            self._call(ec2.associate_address, InstanceId=machine_id, AllocationId=allocation["AllocationId"])
            meta["allocation_id"] = allocation["AllocationId"]
            meta["elastic_ip"] = allocation["PublicIp"]
        ipv4 = meta.get("elastic_ip") or instance.get("PublicIpAddress", "")
        ipv6 = next((a["Ipv6Address"] for ni in instance.get("NetworkInterfaces", []) for a in ni.get("Ipv6Addresses", [])), "")
        return MachineState(id=machine_id, status=status, ipv4=ipv4, ipv6=ipv6, meta=meta)

    def resize_machine(self, machine_id, size, meta=None, on_step=None):
        step = on_step or (lambda _m: None)
        ec2 = self._client("ec2", (meta or {}).get("region", "us-east-1"))
        step("Stopping the instance")
        self._call(ec2.stop_instances, InstanceIds=[machine_id])
        ec2.get_waiter("instance_stopped").wait(InstanceIds=[machine_id])
        step(f"Changing the instance type to {size}")
        self._call(ec2.modify_instance_attribute, InstanceId=machine_id, InstanceType={"Value": size})
        step("Starting the instance")
        self._call(ec2.start_instances, InstanceIds=[machine_id])
        ec2.get_waiter("instance_running").wait(InstanceIds=[machine_id])

    def reboot_machine(self, machine_id, meta=None):
        ec2 = self._client("ec2", (meta or {}).get("region", "us-east-1"))
        self._call(ec2.reboot_instances, InstanceIds=[machine_id])

    def delete_machine(self, machine_id, meta=None):
        meta = meta or {}
        ec2 = self._client("ec2", meta.get("region", "us-east-1"))
        self._call(ec2.terminate_instances, InstanceIds=[machine_id])
        ec2.get_waiter("instance_terminated").wait(InstanceIds=[machine_id])
        if meta.get("allocation_id"):
            self._call(ec2.release_address, AllocationId=meta["allocation_id"])
        if meta.get("security_group"):
            self._call(ec2.delete_security_group, GroupId=meta["security_group"])
