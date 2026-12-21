// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

// Synth test for the Lambda functions in the ZPA connector stack.
// Code.fromInline packages the source as index.py, so the handler of an
// inline function must start with "index.". A different module name
// synthesizes and deploys without error, but the function then fails at
// start-up with Runtime.ImportModuleError. Lambda does not count that
// failure in its Errors metric.

import { test } from 'node:test';
import * as assert from 'node:assert/strict';
import * as cdk from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { ZpaConnectorStack } from '../lib/zpa-connector-stack';
import { loadZpaConfig } from '../lib/config';

// Placeholder values only. Vpc.fromLookup returns a dummy VPC when the
// lookup context is missing, so this test needs no AWS credentials.
const CONTEXT = {
  zpa: {
    account: '111122223333',
    region: 'us-east-1',
    vpcId: 'vpc-0123456789abcdef0',
    privateSubnetIds: ['subnet-0123456789abcdef0', 'subnet-0fedcba9876543210'],
    alarmEmail: 'alerts@example.com',
  },
};

function synth(extra: Record<string, unknown> = {}): Template {
  const app = new cdk.App({ context: { ...CONTEXT, zpa: { ...CONTEXT.zpa, ...extra } } });
  const cfg = loadZpaConfig(app);
  const stack = new ZpaConnectorStack(app, 'TestStack', {
    env: { account: cfg.account, region: cfg.region },
    cfg,
  });
  return Template.fromStack(stack);
}

type LambdaResource = { Properties: { Handler?: string; Code?: { ZipFile?: unknown } } };

test('every inline Lambda function uses the index module as its handler', () => {
  const functions = synth().findResources('AWS::Lambda::Function') as Record<string, LambdaResource>;
  const inline = Object.entries(functions).filter(([, r]) => r.Properties.Code?.ZipFile !== undefined);
  assert.ok(inline.length > 0, 'expected at least one inline Lambda function (the AMI updater)');
  for (const [id, r] of inline) {
    assert.match(String(r.Properties.Handler), /^index\./, `${id} has handler ${r.Properties.Handler}`);
  }
});

test('the AMI updater uses index.lambda_handler and has a dead-letter queue', () => {
  const template = synth();
  const functions = template.findResources('AWS::Lambda::Function', {
    Properties: { Handler: 'index.lambda_handler' },
  }) as Record<string, LambdaResource & { Properties: { DeadLetterConfig?: unknown } }>;
  const updater = Object.values(functions).filter((r) => r.Properties.DeadLetterConfig !== undefined);
  assert.equal(updater.length, 1, 'expected exactly one updater function with a dead-letter queue');
});

test('the AMI updater is not created when enableAmiUpdater is false', () => {
  const functions = synth({ enableAmiUpdater: false }).findResources('AWS::Lambda::Function', {
    Properties: { Handler: 'index.lambda_handler' },
  });
  assert.equal(Object.keys(functions).length, 0);
});


test('the custom RHEL patch baseline is registered to the connector PatchGroup', () => {
  const template = synth();
  template.resourceCountIs('AWS::SSM::PatchBaseline', 1);
  template.hasResourceProperties('AWS::SSM::PatchBaseline', {
    OperatingSystem: 'REDHAT_ENTERPRISE_LINUX',
    PatchGroups: ['zpa-sequential'],
    ApprovalRules: {
      PatchRules: [
        { ApproveAfterDays: 0, ComplianceLevel: 'CRITICAL' },
        { ApproveAfterDays: 0, ComplianceLevel: 'MEDIUM' },
      ],
    },
  });
});

test('the custom patch baseline honours the delay settings', () => {
  const template = synth({ urgentPatchDelayDays: 1, otherPatchDelayDays: 14 });
  template.hasResourceProperties('AWS::SSM::PatchBaseline', {
    ApprovalRules: { PatchRules: [{ ApproveAfterDays: 1 }, { ApproveAfterDays: 14 }] },
  });
});

test('a daily patch scan writes compliance for the connector PatchGroup', () => {
  const template = synth();
  template.hasResourceProperties('AWS::SSM::Association', {
    Name: 'AWS-RunPatchBaseline',
    ScheduleExpression: 'cron(0 7 * * ? *)',
    ApplyOnlyAtCronInterval: true,
    SyncCompliance: 'AUTO',
    Targets: [{ Key: 'tag:PatchGroup', Values: ['zpa-sequential'] }],
    Parameters: { Operation: ['Scan'], RebootOption: ['NoReboot'] },
  });
  synth({ enablePatching: false }).resourceCountIs('AWS::SSM::Association', 0);
});

test('first boot reboots onto the patched kernel as the last step', () => {
  const lts = synth().findResources('AWS::EC2::LaunchTemplate') as Record<string, { Properties: { LaunchTemplateData: { UserData: unknown } } }>;
  const raw = JSON.stringify(Object.values(lts)[0].Properties.LaunchTemplateData.UserData);
  const reboot = raw.indexOf('shutdown -r +1');
  assert.ok(reboot > 0, 'expected a reboot step in user data');
  assert.ok(raw.indexOf('/opt/zscaler/var/provision_key') < reboot, 'the reboot must come after the provisioning key is written');
  assert.ok(raw.indexOf('user-data-completed') < reboot, 'the reboot must come after user data completes');
  const cleanup = raw.indexOf('zpa-kernel-cleanup.service');
  assert.ok(cleanup > 0 && cleanup < reboot, 'the old-kernel clean-up unit must be enabled before the reboot');
  assert.ok(!raw.includes('systemctl disable zpa-kernel-cleanup'), 'the clean-up unit must keep running on every boot');
});

test('the rolling update replaces one connector at a time with a 30-minute pause', () => {
  const groups = synth().findResources('AWS::AutoScaling::AutoScalingGroup') as Record<string, { UpdatePolicy?: { AutoScalingRollingUpdate?: { MaxBatchSize?: number; PauseTime?: string } } }>;
  const policy = Object.values(groups)[0].UpdatePolicy?.AutoScalingRollingUpdate;
  assert.equal(policy?.MaxBatchSize, 1);
  assert.equal(policy?.PauseTime, 'PT30M');
});

test('no patch baseline is created when customPatchBaseline or enablePatching is false', () => {
  synth({ customPatchBaseline: false }).resourceCountIs('AWS::SSM::PatchBaseline', 0);
  synth({ enablePatching: false }).resourceCountIs('AWS::SSM::PatchBaseline', 0);
});
