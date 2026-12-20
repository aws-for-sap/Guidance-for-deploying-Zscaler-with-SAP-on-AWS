<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# AGENTS.md

> **Purpose.** Written for an **AI agent working in a local clone** of this repository: changing a file, validating a change, or deploying the sample to test it. For the domain knowledge and the workflow that turns a requirement into a deployment, load [`SKILLS.md`](SKILLS.md). For a human introduction, start with [`README.md`](README.md).

## Find your way around

| Path | Contains | Organized by |
|------|----------|--------------|
| `bin/cdk-zpa-connector.ts` | App entry. Loads the configuration, creates `ZpaConnectorStack`, adds the cdk-nag `AwsSolutionsChecks` aspect | One file |
| `lib/config.ts` | Typed configuration loader and validation | One interface, `ZpaConfig` |
| `lib/zpa-connector-stack.ts` | The whole stack: KMS key, secret, IAM, security group, launch template, Auto Scaling group, patching, AMI updater, alarms | Top to bottom in build order |
| `lambda/zpa_ami_updater.py` | Weekly AMI check and rolling instance refresh | One handler, `lambda_handler` |
| `scripts/precheck.sh`, `scripts/precheck.ps1` | Read-only prerequisite check | Same checks, two shells |
| `test/zpa-connector-stack.test.ts` | Synth tests: Lambda handlers, patch baseline, daily scan, first-boot reboot order and old-kernel clean-up, rolling update | One `node:test` file, run with `npm test` |
| `assets/amazon-ssm-agent.gpg` | AWS public key that the boot script uses to verify the SSM Agent package | One file |
| `cdk.json` | Default values in the `zpa` context block | Key per setting |
| `architecture.drawio`, `.svg`, `.png` | Diagram. The `.png` and `.svg` are exports of the `.drawio` | One diagram |

Settings are context keys, not folders. To change the fleet size or the schedule, change a `zpa` key. Do not look for a folder for each setting.

## Rules that a change often breaks

- **Do not change the connector security group description** in `lib/zpa-connector-stack.ts`. CloudFormation cannot change it in place and replaces the group. The replacement drops the backend egress rules that the user added by hand. The description text is out of date on purpose. Check `npx cdk diff` and confirm that `ConnectorSg` is not marked `replace`.
- **Clear the cached AMI before a redeploy.** The `ami:` entry in `cdk.context.json` pins the AMI from the first synth. A stale entry makes CloudFormation write the old AMI back. Run `npx cdk context`, then `npx cdk context --reset <N>` for the `ami:` entry.
- **Never put the provisioning key on a command line.** The stack creates the secret with the placeholder `REPLACE_WITH_ZPA_PROVISIONING_KEY`. Each new connector shuts down until the user replaces it. Use a file with `file://` or the console.
- **Egress is TCP 443 to `0.0.0.0/0` only.** The stack adds no backend or DNS egress. Do not add `0.0.0.0/0` for any other port. The user adds backend rules after deployment, scoped to the application CIDRs.
- **Keep the cdk-nag suppression reason next to its resource.** A new finding without a suppression fails `npm run synth`. Write the reason in the `NagSuppressions` call for that resource.
- **Do not commit generated files.** `.gitignore` excludes `*.js`, `*.d.ts`, `cdk.out/` and `cdk.context.json`. The local `cdk.context.json` holds real account and network values. Never copy them into a document or a commit message.
- **`npm run build` writes `.js` and `.d.ts` files next to the sources.** The app runs from the `.ts` files with `tsx`, so these files have no effect. Delete them if they are stale.
- **Do not commit Python byte-code.** `.gitignore` excludes `__pycache__/` and `*.pyc`, which `python -m py_compile` writes.
- **Keep `*.sh` and `assets/*.gpg` on LF line endings.** `.gitattributes` enforces this, including in a Windows checkout.
- **Add the MIT-0 license header to every new source file**, after any shebang. The header is the Amazon copyright line and `SPDX-License-Identifier: MIT-0`.
- **Use placeholder values only**: account `111122223333`, bucket `amzn-s3-demo-bucket`, Region `us-east-1`, domain `example.internal`, CIDR `10.0.0.0/16`.
- **Treat file paths as a public interface.** `README.md` links to the scripts, the diagram files and the `cdk.json` keys by name. Call out a rename or a move in the pull request.

## Validate a change

Run the checks that match what you changed. In your hand-back, say which checks ran and which did not. If a tool is not installed, say so. Do not report the check as passed.

| You changed | Run | Needs credentials |
|-------------|-----|-------------------|
| `bin/` or `lib/` | `npm ci`, then `npm run build` (type check), then `npm test`, then `npm run synth -- -c zpa:account=111122223333 -c zpa:region=us-east-1 -c zpa:vpcId=<vpc> -c zpa:privateSubnetIds=<a>,<b> -c zpa:alarmEmail=<email>` | `npm test` no. `npm run synth` yes, read-only lookups, unless `cdk.context.json` has the cached values |
| `cdk.json` or `lib/config.ts` | The same `npm run synth` command. The loader rejects bad values with a message | Same |
| An existing deployment | `npx cdk diff`. Confirm that `ConnectorSg` is not marked `replace` | Yes, read-only |
| `lambda/zpa_ami_updater.py` | `python -m py_compile lambda/zpa_ami_updater.py`. The repository has no Python tests | No |
| `scripts/precheck.*` | Run it against a test account. See the usage line at the top of the script | Yes, read-only |

`npm test` runs the synth tests in `test/zpa-connector-stack.test.ts` with placeholder values and no AWS credentials. They check the Lambda handler names, the patch baseline and its delays, the daily patch scan, the order of the first-boot reboot and old-kernel clean-up, and the rolling update. Add a test when you change one of these. The full gate is still `npm run synth`, which runs `cdk synth --strict` with the cdk-nag AWS Solutions rule pack.

## Deploy safely

- **Ask before you deploy.** The stack creates billable resources: up to four EC2 instances, two NAT gateways in the usual setup, a KMS key, CloudWatch alarms and a Lambda function. The README cost estimate is about USD 350 to 390 a month for four `m5a.large` connectors. Quote it to the user.
- **Recommend a non-production account**, and run the clean-up steps (`npx cdk destroy`) when the test is finished. The stack keeps the secret, the KMS key and the `/zpa/connector` log group on delete.
- **Run the read-only precheck first**: `scripts/precheck.sh --profile <profile> --region <region> --vpc <vpc-id> --subnets <a>,<b>`, or `scripts\precheck.ps1` on Windows.
- **Leave mutating commands to the user.** This covers `cdk bootstrap`, `cdk deploy`, `cdk destroy`, `put-secret-value` and `authorize-security-group-egress`. Give the exact command and say what to review.
- **Review a change to an existing deployment** with `npx cdk diff` before the user applies it.

## Hand back

At the end of a task, report these items:

1. What changed, by file.
2. Which checks ran and what each returned.
3. Which checks did not run, and why.
4. Which steps remain manual: the provisioning key, the backend and DNS egress rules, the ZPA Admin Portal settings and the Marketplace subscription.
