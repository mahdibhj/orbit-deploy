import type { ProviderKind } from "./api/types";

export type ProviderGuide = {
  kind: ProviderKind;
  name: string;
  tagline: string;
  priceHint: string;
  color: string;
  fields: { key: string; label: string; placeholder?: string; secret?: boolean; hint?: string; options?: { value: string; label: string }[] }[];
  steps: string[];
  link?: { href: string; label: string };
  /** A link that depends on what was picked in the form (OVH: one token page per account region). */
  linkFor?: (values: Record<string, string>) => { href: string; label: string };
};

export const PROVIDERS: ProviderGuide[] = [
  {
    kind: "hetzner",
    name: "Hetzner Cloud",
    tagline: "Low prices, US datacenters in Ashburn (Virginia) and Hillsboro (Oregon).",
    priceHint: "from ≈ $6/month",
    color: "#d50c2d",
    fields: [{ key: "token", label: "API token", placeholder: "64 characters", secret: true }],
    steps: [
      "Open the Hetzner Cloud Console and select (or create) a project.",
      "Go to Security → API tokens → Generate API token.",
      "Give it a name like “orbit”, choose Read & Write, and copy the token (it is shown once).",
    ],
    link: { href: "https://console.hetzner.cloud/", label: "Open Hetzner Console" },
  },
  {
    kind: "digitalocean",
    name: "DigitalOcean",
    tagline: "Simple and friendly, with datacenters on every continent.",
    priceHint: "from $6/month",
    color: "#0069ff",
    fields: [{ key: "token", label: "Personal access token", placeholder: "dop_v1_…", secret: true }],
    steps: [
      "Open the DigitalOcean control panel → API (bottom left).",
      "Click Generate New Token, name it “orbit”, pick Full Access (or read + write for Droplets and SSH keys).",
      "Copy the token (it starts with dop_v1_ and is shown once).",
    ],
    link: { href: "https://cloud.digitalocean.com/account/api/tokens", label: "Open API tokens" },
  },
  {
    kind: "aws",
    name: "Amazon Web Services",
    tagline: "EC2 in every AWS region. Orbit adds an Elastic IP and a security group.",
    priceHint: "from ≈ $15/month",
    color: "#ff9900",
    fields: [
      { key: "access_key_id", label: "Access key ID", placeholder: "AKIA…" },
      { key: "secret_access_key", label: "Secret access key", secret: true },
    ],
    steps: [
      "Open IAM → Users → Create user, name it “orbit” (no console access needed).",
      "Attach the policies AmazonEC2FullAccess and AmazonSSMReadOnlyAccess.",
      "Open the user → Security credentials → Create access key → “Application running outside AWS”.",
      "Copy the access key ID and the secret access key.",
    ],
    link: { href: "https://console.aws.amazon.com/iam/home#/users", label: "Open IAM users" },
  },
  {
    kind: "ovh",
    name: "OVHcloud",
    tagline: "Datacenters in Canada, the US and Europe, hourly billing, no egress fees.",
    priceHint: "from ≈ $12/month",
    color: "#000e9c",
    fields: [
      {
        key: "endpoint",
        label: "Account region",
        options: [
          { value: "ovh-ca", label: "OVHcloud Canada (ca.ovh.com), prices in CAD" },
          { value: "ovh-us", label: "OVHcloud US (us.ovhcloud.com), prices in USD" },
          { value: "ovh-eu", label: "OVHcloud Europe (ovh.com), prices in EUR" },
        ],
      },
      { key: "project_id", label: "Public Cloud project ID", placeholder: "32 hex characters", hint: "Public Cloud → your project: the ID under its name." },
      { key: "application_key", label: "Application key" },
      { key: "application_secret", label: "Application secret", secret: true },
      { key: "consumer_key", label: "Consumer key", secret: true },
    ],
    steps: [
      "In the OVHcloud Control Panel, open Public Cloud and create a project (or select one). Copy its ID, shown under the project name.",
      "Open the token page (link below), log in, and name the application “orbit”.",
      "Rights: GET, POST, PUT and DELETE, each on /cloud/project/* (the link pre-fills them). Validity: Unlimited.",
      "Click Create: copy the application key, the application secret and the consumer key (shown once).",
    ],
    linkFor: (values) => {
      const [host, name] =
        values.endpoint === "ovh-us" ? ["api.us.ovhcloud.com", "US"] : values.endpoint === "ovh-eu" ? ["eu.api.ovh.com", "Europe"] : ["ca.api.ovh.com", "Canada"];
      return { href: `https://${host}/createToken/?GET=/cloud/project/*&POST=/cloud/project/*&PUT=/cloud/project/*&DELETE=/cloud/project/*`, label: `Open the OVH token page (${name})` };
    },
  },
  {
    kind: "demo",
    name: "Demo cloud",
    tagline: "Try every feature with simulated servers. Free, nothing is created anywhere.",
    priceHint: "free",
    color: "#7c6cf6",
    fields: [],
    steps: ["Nothing to do: Orbit simulates the machines, the deployments, the metrics and the backups."],
  },
];

export const providerGuide = (kind: string) => PROVIDERS.find((p) => p.kind === kind);

export const STORAGE_GUIDES: Record<string, { steps: string[]; endpoint?: string; regionHint?: string }> = {
  aws: {
    steps: ["Create a private S3 bucket.", "Create an IAM user with s3:PutObject, s3:GetObject, s3:ListBucket and s3:DeleteObject on it.", "Create an access key for that user."],
    regionHint: "e.g. ca-central-1 (Montreal) or us-east-1",
  },
  do_spaces: {
    steps: ["Spaces Object Storage → Create a Space (restrict file listing).", "API → Spaces Keys → Generate New Key."],
    endpoint: "https://tor1.digitaloceanspaces.com",
    regionHint: "tor1 (Toronto), nyc3 or sfo3",
  },
  ovh: {
    steps: [
      "Public Cloud → Object Storage → Create an object container: S3 API, private.",
      "Public Cloud → Users & Roles → Add user with the “ObjectStore operator” role.",
      "On that user: … → Generate S3 credentials (access key + secret).",
    ],
    endpoint: "https://s3.bhs.io.cloud.ovh.net",
    regionHint: "bhs (Beauharnois, Quebec)",
  },
  r2: {
    steps: ["Cloudflare dashboard → R2 → Create bucket.", "R2 → Manage API tokens → Create token with Object Read & Write on that bucket."],
    endpoint: "https://<account-id>.r2.cloudflarestorage.com",
    regionHint: "auto",
  },
  backblaze: {
    steps: ["Buckets → Create a Bucket (private).", "Application Keys → Add a New Application Key with read & write on it."],
    endpoint: "https://s3.ca-east-006.backblazeb2.com",
    regionHint: "ca-east-006 (Toronto), us-east-005 or us-west-004",
  },
  minio: { steps: ["Create a bucket and an access key with read & write on it."], endpoint: "https://minio.example.com" },
};

export const TEMPLATE_ICONS: Record<string, string> = { "django-next": "🧩", nextjs: "▲", django: "🐍", compose: "🐳" };
