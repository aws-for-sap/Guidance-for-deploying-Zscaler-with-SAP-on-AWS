<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: MIT-0 -->

# Zscaler ZPA App Connector fleet skill

> **Purpose.** Written for an **AI agent**. If you are reading it yourself, start with [`README.md`](README.md). Load this file so that the agent can reason about the ZPA App Connector fleet: what it is, when it fits, and how to turn a requirement into a correct, validated deployment.
>
> **Order of authority.** (1) The `zpa` block in [`cdk.json`](cdk.json) and the `ZpaConfig` interface in [`lib/config.ts`](lib/config.ts). (2) The matching section of [`README.md`](README.md). (3) The public documentation linked at the end of this file. (4) This file. Where a higher source and this file disagree, the higher source wins.
>
> **If you cannot read a source,** say so in the hand-back and name what you were unable to check. Never build a command or a parameter from memory.
>
> **Version.** Package version 1.0.0, 2026-11-25.

## How to use this skill

Match the request, then read the section that the table names. You do not need to read this file from start to finish.

| The user asks | Go to | Read |
|---------------|-------|------|
| What is this, and how does it work | [What it is](#what-it-is) | Knowledge |
| Is this the right tool for us | [When to use it](#when-to-use-it) | Knowledge |
| Deploy it for us | [Intake](#intake), then [Hand back](#hand-back) | Generator |
| The connectors do not start or do not enroll | [Troubleshoot](#troubleshoot) | Both |
| Redeploy or update the AMI | [Constraints that bite](#constraints-that-bite) | Knowledge |
| Change the fleet size, schedule or encryption | [Extend an existing deployment](#extend-an-existing-deployment) | Generator |
| Users cannot reach an SAP system | [Troubleshoot](#troubleshoot) | Both |

Five rules always apply:

1. **Ground the request first.** Read the README sections on prerequisites and key design decisions before you answer.
2. **Check the fit before you recommend the sample.** Say when it is the wrong tool.
3. **Never invent a parameter, a context key or an API field.** Read `lib/config.ts`.
4. **Read the source, then review your result against the same source.**
5. **The authoritative gate is `npm run synth` for the code and `npx cdk diff` for a change to an existing stack.** The read-only precheck covers the account prerequisites. No offline check replaces them.

## What it is

The sample is an AWS CDK app in TypeScript. It deploys a Zscaler ZPA App Connector fleet into an existing VPC. The fleet runs in an Auto Scaling group across two private subnets in two Availability Zones.

Each connector opens outbound TLS tunnels to the Zscaler cloud on TCP 443. The security group has no inbound rule. Administration uses AWS Systems Manager Session Manager. The provisioning key is held in AWS Secrets Manager. A weekly Systems Manager Maintenance Window patches one connector at a time, and a daily scan keeps patch compliance current. Each new connector installs all updates at first boot, reboots once onto the patched kernel, and removes the older kernels on that boot. A weekly Lambda function moves the fleet to a newer Marketplace AMI. CloudWatch alarms report the failures that are specific to the connector. See the README sections "Key design decisions" and "Monitoring and alerting".

## Constraints that bite

| Constraint | Symptom | Fix |
|------------|---------|-----|
| The secret holds a placeholder after deployment | New connectors log `[FATAL] Provisioning key missing or still the placeholder` and shut down. The Auto Scaling group replaces them in a loop | The user stores the key with `put-secret-value` from a file, then starts an instance refresh |
| The stack adds no backend or DNS egress | Connectors enroll, but users cannot reach the SAP systems | The user adds scoped egress rules to the `SecurityGroupId` output (README Step 4.5). If the VPC uses AmazonProvidedDNS, no DNS rule is needed |
| `cdk.context.json` caches the AMI and the VPC lookup | A redeploy writes the old AMI back into the launch template | Reset the `ami:` entry with `npx cdk context --reset <N>` before the redeploy |
| A changed security group description replaces the group | The replacement group has no backend egress. Access to the applications stops | Leave the description unchanged. Check `npx cdk diff` for `replace` on `ConnectorSg` |
| Marketplace terms are not accepted in the account | The Auto Scaling group cannot launch instances | The user accepts the subscription on the console. No API accepts the terms |
| `AWSServiceRoleForAutoScaling` does not exist | The KMS key policy is rejected at deployment | In a new account, the user creates the role once with `aws iam create-service-linked-role --aws-service-name autoscaling.amazonaws.com` |
| Five failed enrollments cause a 6-hour backoff | A connector is up but not connected. The enrollment-backoff alarm fires | Fix the cause. Then restart the service through Session Manager with `systemctl restart zpa-connector` |
| The provisioning key reuse limit equals the fleet size | The first AMI refresh fails enrollment and rolls back | Size the limit for connected and retained disconnected connectors. See the README section "Size and restrict the provisioning key" |
| The `secretName` secret or the `/zpa/connector` log group exists | A redeploy fails | Delete the log group, and delete the secret or choose another `secretName` |

## When to use it

Use this sample when the user needs a highly available ZPA App Connector fleet in an AWS VPC, with patching and alarms built in. The README states that the sample is a non-production reference. Say so, and recommend a security review before production use.

Do not use it in these cases:

- The user has no ZPA tenant or provisioning key. The user buys the license from Zscaler.
- The user needs a single connector or a different appliance role. The stack builds a fleet of at least two.
- The user wants the stack to create the VPC, the NAT gateways or the Transit Gateway attachments. The sample uses existing ones.

## Intake

Ask in the customer's words. Translate to context keys yourself. Each tier has a default and a flag in the hand-back.

**Crucial.** The result is wrong on a guess. Ask, offer options, and proceed without an answer only if the user says so. Mark the part 🔴.

- The VPC and the two private subnets in different Availability Zones (`vpcId`, `privateSubnetIds`). Each subnet must be /28 or larger.
- The account and Region (`account`, `region`).
- How the VPC reaches the internet on TCP 443: regional NAT gateway, zonal NAT gateways or a central egress VPC.
- The backend CIDRs and ports that the connectors must reach, and whether the VPC uses AmazonProvidedDNS or its own DNS servers. These values go into the manual egress rules.
- Whether the Marketplace subscription is accepted in this account.
- The email address that receives alarms (`alarmEmail`). It is required when `enableAlarms` is true.
- The reuse limit and the retention period that apply to the provisioning key in the ZPA tenant.

**Important.** A safe default exists. Ask once. Then use the default and mark the part 🟡.

- The fleet size (`minCapacity`, `maxCapacity`, `desiredCapacity`). Default: 2, 4, 4.
- The patch window (`patchWindowCron`) and the AMI check time (`amiUpdaterCron`). Defaults: `cron(0 3 ? * SAT *)` and `cron(0 0 ? * SUN *)`, both UTC. The patch default is a placeholder.
- Whether the AMI updater starts the refresh itself (`amiUpdaterInstanceRefresh`). Default: `true`. Set `false` for notify-only.
- Customer managed KMS key or AWS managed keys (`encryptionKeyType`). Default: `customer-managed`.

**Good to have.** A safe default exists. Do not press. Apply the default and mark the part 🟢.

- `instanceType`. Default: `m5a.large`.
- `volumeSizeGiB`. Default: 80.
- `secretName`. Default: `zpa-connector`.
- `patchGroup`. Default: `zpa-sequential`.
- `enableAmiUpdater`, `enablePatching`, `enableAlarms`. Default: all `true`.
- `customPatchBaseline`. Default: `true`. With `false`, the account's default RHEL baseline decides which patches are approved and when.
- `urgentPatchDelayDays`, `otherPatchDelayDays`. Default: both `0`, so patches are approved on release and installed at the next weekly window.

## Assembly order

Read the page in the second column before you write the part in the third column.

| Step | Read first | Produces | Depends on |
|------|------------|----------|------------|
| 1 | README "Prerequisites" and "Subnet sizing" | The answers to the crucial intake questions | None |
| 2 | README "Configure ZPA", "Before you deploy" | App Connector group and provisioning key (the user does this in the ZPA Admin Portal) | Step 1 |
| 3 | README "Step 0" and `scripts/precheck.*` | The precheck command | Step 1 |
| 4 | README "Parameters" and `lib/config.ts` | The `zpa` block or the `-c zpa:<key>=<value>` flags | Step 1 |
| 5 | README "Step 2" to "Step 3" | The synth, diff and deploy commands | Step 4 |
| 6 | README "Step 4" | The `put-secret-value` and instance refresh commands | Step 5 |
| 7 | README "Step 4.5" | The backend and DNS egress commands | Step 1 |
| 8 | README "Step 5" and "After you deploy" | The verification list and the ZPA application segments | Steps 6 and 7 |

## Constraint checklist

**Acceptance checks.**

- [ ] `account`, `region`, `vpcId` and `privateSubnetIds` are set, and exactly two subnets are listed.
- [ ] `minCapacity` is 2 or more, and `desiredCapacity` is between `minCapacity` and `maxCapacity`.
- [ ] `alarmEmail` is set, or `enableAlarms` is `false`.
- [ ] `encryptionKeyType` is `aws-managed` or `customer-managed`.
- [ ] `npm run synth` finishes with no cdk-nag error.

**Intent checks.**

- [ ] The secret still holds the placeholder until the user replaces it. The hand-back says so.
- [ ] The backend egress rules and the DNS rule (if needed) are in the hand-back as manual steps.
- [ ] The `ami:` entry in `cdk.context.json` is cleared before a redeploy.
- [ ] The alarm email subscription is confirmed. Without confirmation, no alarm email arrives.
- [ ] The patch window and the AMI check time do not overlap and are outside peak SAP use.

**Verification checks.**

- [ ] In the ZPA Admin Portal, under **Private Infrastructure**, **App Connectors**, the connectors show as connected in the right group.
- [ ] The `/zpa/connector` log group has a `messages` and a `user-data` stream for each instance.
- [ ] All alarms are in the `OK` state.
- [ ] After the user ends one connector, the Auto Scaling group replaces it and the new one enrolls.

## Validate

Creating or changing billable resources belongs to the user. Give the exact command, say what to review in the output, and ask the user to send back the error if it fails.

```bash
npx cdk bootstrap aws://111122223333/us-east-1
npx cdk diff
npx cdk deploy
```

Review the `diff` output for `replace` on `ConnectorSg`, and for the AMI ID in the launch template. Offline checks do not replace this step.

You can run these read-only commands when the user has set up the profile: `npm run synth`, `npx cdk diff`, `npx cdk context`, `scripts/precheck.sh` and `scripts/precheck.ps1`.

## Choose the deployment option

| If the user needs | Use |
|-------------------|-----|
| Automatic fleet updates with rollback | `amiUpdaterInstanceRefresh=true` (default) |
| A human review before each AMI rollout | `amiUpdaterInstanceRefresh=false`. The updater creates the launch template version and notifies. The user starts the refresh |
| No dedicated KMS key | `encryptionKeyType=aws-managed`. AWS managed and AWS owned keys replace the stack key. A small key for the alarm topic remains when alarms are on |
| Patching with no AMI updater | `enableAmiUpdater=false`. Keep `enablePatching=true` |

## Hand back

Deliver all five items:

1. **The result**: the `zpa` block or the `-c` flags, the commands, and the checks that ran.
2. **The deployment option and why.**
3. **The residual manual steps** that no template can do:
   - Accept the Marketplace subscription.
   - Create the App Connector group and the provisioning key in the ZPA Admin Portal.
   - Store the key in the secret, then start an instance refresh.
   - Add the backend and DNS egress rules (Step 4.5).
   - Confirm the alarm email subscription.
   - Create the application segments and access policies in the ZPA Admin Portal.
   - Delete the key, the connectors and the group in the ZPA Admin Portal after `cdk destroy`.
4. **The flag report**: every default or assumption, with the part it affects, marked 🔴, 🟡 or 🟢.
5. **What cannot be observed here**, and why. Examples are the Marketplace subscription state, the ZPA tenant settings and the live connector status.

## Troubleshoot

Work through the causes in this order. Ask for the evidence in the second column. The user runs every command and pastes the result.

| Symptom | Ask for | Likely cause, most likely first |
|---------|---------|---------------------------------|
| No connectors appear in the ZPA Admin Portal | The `/zpa/connector` `user-data` stream, and the EC2 console output of one instance | The secret still holds the placeholder. The Marketplace subscription is missing. The subnets have no route to the internet on TCP 443 |
| Instances start and shut down in a loop | The `[FATAL]` line in `/var/log/user-data.log` | Placeholder key. AMI integrity check failed. CloudWatch agent did not verify or start |
| A connector is up but shows as disconnected | The `re-enrollment in 6 hours` count in the log, and the alarm state | Enrollment backoff after five failures. Wrong or exhausted key. OAuth 401 responses |
| The AMI refresh rolled back | The AMI updater log and the state of the enrollment-backoff and OAuth 401 alarms | The key reuse limit is too low. The new image failed enrollment |
| Connectors are connected, but users cannot reach SAP | The security group egress rules, the application segment ports and the route to the SAP VPC | Missing backend egress. The ports differ from the segment. No return route. DNS egress is missing for custom DNS servers |
| A redeploy launches an older AMI | `npx cdk context` output | A stale `ami:` entry in `cdk.context.json` |
| No alarm email arrives | The SNS subscription status | The subscription is not confirmed |

Report the finding in the customer's terms, name the section, and propose the fix as a minimal diff.

## Extend an existing deployment

1. Read the existing `zpa` block, the stack outputs and the `cdk.context.json` entries. Follow their names.
2. Run only the intake questions that the change needs.
3. Check how the change interacts with what exists. A change to the security group description replaces the group. A new AMI needs a cleared cache entry.
4. Hand back a minimal diff, the affected sections and the flag report.

If the sample cannot do what the user asks, say so and name what can.

## Worked example

> *We need two ZPA connectors in a test VPC for our SAP landscape. The VPC has a central egress VPC. The SAP systems are in 10.0.0.0/16. We use the Amazon DNS server.*

**Translate.** Two connectors map to `minCapacity=2`, `maxCapacity=4` and `desiredCapacity=2`. Central egress needs no public subnet. The backend CIDR is `10.0.0.0/16`. AmazonProvidedDNS needs no DNS rule.

**Intake.** The user gives the VPC, two private /28 subnets in two Availability Zones, the account, `us-east-1` and an alarm email. The Marketplace subscription is accepted. The key limit is not known, so mark it 🔴 and ask the user to size it for retained disconnected connectors.

**Assemble.** Run the precheck. Write the `-c` flags. Run `npm run synth`. The user runs `cdk bootstrap`, `cdk diff` and `cdk deploy`. Then the user stores the key, starts the refresh and adds the SAP egress rules.

**Constraint check.** The secret holds the placeholder until Step 4. The egress rules are manual. The alarm subscription needs confirmation.

**Hand back.** The five items from the [Hand back](#hand-back) section, with the key limit flagged 🔴 and the fleet size flagged 🟡.

## Quick-reference facts

| Fact | Value |
|------|-------|
| Marketplace product code | `by1wc5269g0048ix2nqvr0362` |
| Stack name | `zpa-connector-<region>` |
| Default instance type | `m5a.large` |
| Default capacity (min, max, desired) | 2, 4, 4 |
| Default secret name | `zpa-connector` |
| Placeholder secret value | `REPLACE_WITH_ZPA_PROVISIONING_KEY` |
| Log group | `/zpa/connector` |
| CloudWatch agent configuration parameter | `/zpa/cloudwatch-agent/config` |
| Default patch window | `cron(0 3 ? * SAT *)`, UTC |
| Default AMI check | `cron(0 0 ? * SUN *)`, UTC |
| Patch concurrency | One connector at a time (`MaxConcurrency=1`) |
| Patch approval (custom baseline) | All security and bugfix patches on release (both delays `0`); installed at the next weekly window |
| Patch compliance scan | Daily at 07:00 UTC, only at that time, `Operation=Scan`, no reboot |
| Rolling update | One connector at a time, 30-minute pause after each |
| AMI refresh health range | 75 percent minimum, 125 percent maximum, automatic rollback |
| Enrollment backoff | 6 hours after five consecutive failures |
| Stack outputs | `AsgName`, `LaunchTemplateId`, `SecretArn`, `SecretKmsKeyArn`, `SecurityGroupId`, `LogGroup`, `ManualBackendEgressStep`, `ActionRequired` |

## Authoritative references

- [Zscaler and AWS Deployment Guide](https://help.zscaler.com/zscaler-technology-partners/zscaler-and-aws-deployment-guide)
- [Zscaler ZPA App Connector on AWS Marketplace](https://aws.amazon.com/marketplace/pp/prodview-cvvqe5hxw2bku)
- [Logging session activity](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-logging.html), AWS Systems Manager User Guide
- [Subnet CIDR blocks](https://docs.aws.amazon.com/vpc/latest/userguide/subnet-sizing.html), Amazon VPC User Guide
- This repository: [`README.md`](README.md), [`AGENTS.md`](AGENTS.md)

## Revision history

| Date | Change |
|------|--------|
| 2026-11-25 | First version. |
