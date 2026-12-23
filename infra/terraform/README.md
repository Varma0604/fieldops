# AWS demonstration plan

This module replaces the starter task definition with one disposable EC2 host for the Compose services. It uses an existing public subnet with outbound internet access, a private S3 application archive, Systems Manager access, encrypted root storage, and CloudWatch container logs. The security group has no inbound rules. Access the dashboard using a local port forward. No public dashboard URL is generated.

**Unapplied.** The module is intended for synthetic data only. A change to the bundle or AMI may replace the host and destroy its local data. There is no high availability or managed backup. Use a fresh Terraform state, separate from any existing deployment. Review costs for EC2, EBS, public IPv4, storage, traffic, and logs with the account owner.

## Prepare and review

Use Python 3.12, Terraform 1.11.4, AWS CLI, and the Session Manager plugin. From this directory run

```bash
python3 package.py
tar tzf fieldops.tgz
terraform fmt -check
terraform init
terraform validate
aws sts get-caller-identity
```

Inspect the file list and YAML for private information. Supply `TF_VAR_account_id`, `TF_VAR_region`, and `TF_VAR_subnet_id` for the approved sandbox. The account guard should match the identity shown above. The subnet needs DNS and an internet gateway route. Check the plan before deciding whether to create paid resources.

```bash
terraform plan -out=demo.tfplan
terraform show demo.tfplan
```

## Only after deployment approval

```bash
terraform apply demo.tfplan
export AWS_DEFAULT_REGION="$TF_VAR_region"
id=$(terraform output -raw instance_id)
aws ssm start-session --target "$id"
```

On the host check `sudo cloud-init status --wait`, `sudo test -f /opt/fieldops/.ready`, and `cd /opt/fieldops && sudo docker compose ps`. For bootstrap failures inspect `/var/log/cloud-init-output.log`. Confirm all containers run, the API responds, and the metrics target is up. Exit the shell. From the original local terminal run

```bash
aws logs tail "$(terraform output -raw log_group)" --since 10m
aws ssm start-session --target "$id" --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["3000"],"localPortNumber":["13000"]}'
```

Open [the forwarded dashboard](http://127.0.0.1:13000) only while the tunnel is active. Verify both tenants. Bootstrap runs the demo with one worker job. Replay the same offset through the worker and verify 250 additional duplicates. To inspect Prometheus forward port 9090 to 19090. Save redacted evidence with the deployment date and delete any screenshots containing private data.

## Teardown

This deletes the demo database and logs. Preserve approved evidence first. Confirm the state and account, review `terraform plan -destroy`, and run `terraform destroy` only for the disposable stack when authorized. Verify removal in AWS. Keep state, plans, environment files, and credentials out of source control.
