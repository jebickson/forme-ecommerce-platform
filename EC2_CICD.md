# Approved EC2 deployments

**Target** `shop-cloud-jebickson` in AWS Sydney (`ap-southeast-2`), using the existing checkout at `/home/ubuntu/forme-ecommerce-platform` and [JebicksonShop storefront](https://3-26-206-124.sslip.io).

Platform CI runs the eight backend jobs, frontend lint and TypeScript, and the Next.js production build for each eligible `main` candidate. A reviewer then approves that exact run in the `production` environment. The approved job obtains short-lived AWS credentials through GitHub OIDC and sends only the commit SHA to Systems Manager. Leave deployments disabled while setting this up. The existing isolated `full-stack` and **Deployment rehearsal** workflows can run independently with fixture payments and Mailpit.

## 1. Set up AWS in the console

1. Select **Asia Pacific (Sydney)**. In **EC2 → Instances**, record the existing instance ID for `3.26.206.124` and your 12-digit AWS account ID. Under **Actions → Security → Modify IAM role**, attach an EC2 instance role with the AWS-managed `AmazonSSMManagedInstanceCore` policy. If the node already has an instance role, keep it and add the policy if missing. In **Systems Manager → Fleet Manager → Managed nodes**, confirm this instance is Online with SSM Agent 3.3.2746.0 or later. SSM Agent uses outbound HTTPS to the regional SSM and SSM Messages endpoints. Keep your existing inbound firewall and Caddy configuration. [AWS instance permissions](https://docs.aws.amazon.com/systems-manager/latest/userguide/setup-instance-permissions.html) · [SSM document parameter interpolation](https://docs.aws.amazon.com/systems-manager/latest/userguide/documents-schemas-features.html)
2. Under **IAM → Identity providers → Add provider**, choose **OpenID Connect**. Use `https://token.actions.githubusercontent.com` as the provider URL and `sts.amazonaws.com` as the audience. Reuse that provider if it already exists. In **IAM → Roles → Create role → Custom trust policy**, replace `ACCOUNT_ID` below and create `JebicksonShopGitHubDeploy`. [AWS GitHub OIDC trust guidance](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html)

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"},
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {"StringEquals": {
      "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub": "repo:jebickson/forme-ecommerce-platform:environment:production"
    }}
  }]
}
```

3. Attach the following inline policy to that GitHub role. Replace `ACCOUNT_ID` and `INSTANCE_ID` with the existing host's values. AWS defines `GetCommandInvocation` without resource-level permissions, so the policy restricts it by region and GitHub queries status only. If the account shares Sydney with sensitive SSM commands, review the metadata access implied by this permission before enabling. Keep authorization for creating or changing SSM documents in your operator account. [AWS Systems Manager IAM action reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ssm.html)

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": "ssm:SendCommand", "Resource": [
      "arn:aws:ssm:ap-southeast-2:ACCOUNT_ID:document/JebicksonShopDeploy",
      "arn:aws:ec2:ap-southeast-2:ACCOUNT_ID:instance/INSTANCE_ID"
    ]},
    {"Effect": "Allow", "Action": "ssm:GetCommandInvocation", "Resource": "*",
     "Condition": {"StringEquals": {"aws:RequestedRegion": "ap-southeast-2"}}}
  ]
}
```

4. Under **Systems Manager → Documents → Create document → Command or Session**, create a **Command** document named `JebicksonShopDeploy` with the contents of `infrastructure/cloud/ssm-deploy.json`. The workflow pins document version `1`. The document runs a fixed root-owned launcher as `ubuntu` and accepts one validated SHA. Review future document revisions separately. The host `ubuntu` account already controls Docker and must be treated as privileged.

## 2. Prepare the existing Ubuntu host

After approving source transfer, make the reviewed launcher available on the host. The runbook assumes the repo is in the state corresponding to the running release. If the first `main` diff includes cloud Compose changes, migrations, or this launcher, apply and verify that baseline through the existing operator procedure in [AWS_INTEGRATION.md](AWS_INTEGRATION.md) and [BACKUP.md](BACKUP.md) before using the automatic application lane. Keep a clean Git checkout. Keep provider environment files and Restic credentials in the existing private state directory. For a private repository, configure a read-only GitHub deploy key on EC2, use the canonical SSH `origin`, and verify GitHub's host key in `~ubuntu/.ssh/known_hosts`. The GitHub runner needs no SSH key. [GitHub SSH host fingerprints](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints)

```bash
cd ~/forme-ecommerce-platform
git status --porcelain
git rev-parse --short HEAD
command -v docker git python3 restic
docker compose version
docker info --format '{{.DockerRootDir}}'
df -h . /var/lib/docker
free -m
P=shop-cloud-jebickson
STATE="$PWD/.local-backups/cloud-deployment/$P"
test -f "$STATE/bootstrapped"
test -f "$STATE/backup.json"
python3 infrastructure/cloud/manage.py "$P" --ec2 --brevo --razorpay-test validate
python3 infrastructure/backup/backup.py --config "$STATE/backup.json" list
```

If the EC2 encrypted backup repository hasn't been initialized yet, run `python3 infrastructure/cloud/manage.py "$P" --ec2 backup-init`. If the existing backup is inaccessible, resolve that before enabling deployment. To verify the existing repository locally on EC2, run `python3 infrastructure/backup/backup.py --config "$STATE/backup.json" check` during a low-traffic period. The deployment uses the existing local-only EC2 backup repository and leaves the separate local Google Drive schedule alone.

```bash
sudo install -d -o root -g root -m 0755 /usr/local/libexec /etc/jebicksonshop
sudo install -o root -g root -m 0755 infrastructure/cloud/deploy_ec2.py /usr/local/libexec/jebicksonshop-deploy.py
printf '%s\n' 'brevo+razorpay-test' | sudo tee /etc/jebicksonshop/deployment-mode >/dev/null
sudo chown root:root /etc/jebicksonshop/deployment-mode
sudo chmod 0644 /etc/jebicksonshop/deployment-mode
```

Use `brevo+razorpay-test` for the currently described integrated host. If EC2 still runs another configuration, use the matching `demo`, `brevo`, or `razorpay-test` and corresponding `manage.py` flags. The launcher validates the cloud configuration and compares provider settings with the running containers before it can replace any images. It uses 6 GiB of free disk as a minimum on both the checkout and Docker filesystems. Keep the existing cloud memory admission and sequential build checks. A consistent pre-deployment backup briefly pauses application writers, so approve runs during a maintenance window.

## 3. Protect and enable the workflow in GitHub

1. Under **Settings → Actions → General**, keep the default `GITHUB_TOKEN` read-only. Protect `main` with required reviews and status checks. Require review for workflow, cloud and deployer changes.
2. Under **Settings → Environments**, create `production`. Under **Deployment branches and tags**, select **Selected branches and tags** and allow only the branch `main`. Set **Required reviewers**, enable **Prevent self-review** and disable bypass by administrators where the plan offers it. Environment-based OIDC trust makes this branch rule important. If GitHub Free doesn't offer required reviewers for this repo's visibility, keep deployment disabled and use the existing manual EC2 procedures. A manual dispatch alone does not provide the reviewer gate. [GitHub environment protection rules](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)
3. In the `production` environment's **Variables**, add `SHOP_DEPLOY_ROLE_ARN` with the IAM role ARN and `SHOP_EC2_INSTANCE_ID` with the existing instance ID. Neither is a secret. Keep Brevo, Razorpay, Restic and application credentials on EC2.
4. After the workflow and protections are in place, create repository variable `SHOP_EC2_DEPLOY_ENABLED=true` under **Settings → Secrets and variables → Actions → Variables**. Future eligible `main` pushes enter the same reviewer queue after validation. For a private repository, `SHOP_ALLOW_PRIVATE_CI` must also be enabled under the existing CI free-usage policy. If CI jobs are skipped, deployment stays skipped.
5. For the first approved run use **Actions → Platform CI → Run workflow → main → deploy** or run the command below. Confirm the reviewed commit and that the deployment job is waiting for review. Approve only after checking the CI results and confirming the maintenance window. GitHub and the Ubuntu host enforce separate concurrency locks.

```bash
gh workflow run ci.yml --repo jebickson/forme-ecommerce-platform --ref main -f verification=deploy
gh run list --repo jebickson/forme-ecommerce-platform --workflow ci.yml --limit 5
```

## Failure and rollback

Application updates are built sequentially and only changed application containers are recreated. Shared runtime library changes may rebuild multiple services. The launcher verifies health for all eight services, Next.js, the seven PostgreSQL containers, Redis, RabbitMQ and Caddy, confirms installed Alembic heads, and checks the public HTTPS storefront and catalog. It rejects migrations, cloud configuration changes and unclassified files for operator review. It never upgrades or downgrades schemas. Changes in the approved commit must fast-forward the current checkout, and `main` is checked again after the build.

On an unsuccessful cutover, the launcher retags the retained previous image IDs, returns the checkout to the previous commit, restores affected containers and tests health again. If a command is cancelled, the GitHub run can end before the SSM invocation does. Check that the SSM command has finished before attempting recovery. The private `deployment-receipt.json` holds the previous commit, saved image tags and stage. An incomplete receipt blocks later runs. Keep those images and the receipt until the release is verified. Remove old rollback tags only as a separately reviewed maintenance task after confirming they are no longer needed.

For an interrupted rollout or manual application rollback, set `SHOP_EC2_DEPLOY_ENABLED=false` in GitHub, check the SSM command reached a terminal state, then run this from the existing Ubuntu checkout. Operator review is required before retagging or recreating anything.

```bash
cd ~/forme-ecommerce-platform
P=shop-cloud-jebickson
STATE="$PWD/.local-backups/cloud-deployment/$P"
cat "$STATE/deployment-receipt.json"
flock -n "$STATE/deployment.lock" bash -e -s <<'BASH'
P=shop-cloud-jebickson
STATE="$PWD/.local-backups/cloud-deployment/$P"
RECEIPT="$STATE/deployment-receipt.json"
git diff --quiet HEAD
test -z "$(git status --porcelain)"
python3 - "$RECEIPT" <<'PY'
import json, sys
from pathlib import Path
record = json.loads(Path(sys.argv[1]).read_text())
print('Previous commit:', record['previous'])
print('Affected services:', ', '.join(record['services']))
PY
read -r -p 'Type ROLLBACK to restore the displayed release: ' ANSWER </dev/tty
test "$ANSWER" = ROLLBACK
python3 - "$RECEIPT" <<'PY'
import importlib.util, json, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location('deploy', '/usr/local/libexec/jebicksonshop-deploy.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)
receipt = json.loads(Path(sys.argv[1]).read_text())
compose = deploy.compose_for(deploy.provider_mode())
deploy.git('switch', '--detach', receipt['previous'])
for service, (saved, original) in receipt['images'].items():
    deploy.run(['docker', 'image', 'tag', saved, original], f'Restore {service} image')
if receipt['stage'] == 'backing-up':
    deploy.run(compose + ['start', '--wait', *deploy.APPS[:-1]], 'Resume application writers after interrupted backup')
for service in receipt['services']:
    deploy.start_service(compose, service)
deploy.verify_provider_settings(compose)
deploy.health(compose)
deploy.write_receipt(receipt, 'rolled-back')
PY
BASH
```

For required schema changes or database recovery, restore and rehearse in an isolated Compose project using [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md). Keep the original volumes and current data for reconciliation. The deployment and application rollback procedures use the existing database volumes and HTTPS certificates.
