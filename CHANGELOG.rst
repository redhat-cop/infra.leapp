======================================
Ansible Leapp Collection Release Notes
======================================

.. contents:: Topics

v1.8.0
======

Minor Changes
-------------

- analysis, upgrade - add ``leapp_cdn_organization`` and ``leapp_cdn_activation_key`` to register the host with the Red Hat CDN using an activation key, like the existing Satellite pair. ``subscription-manager`` is installed when missing.
- analysis, upgrade - add ``leapp_target_os`` and ``leapp_target_version`` to pass ``--target-os`` and ``--target`` to leapp, enabling conversions of EL8/EL9 CentOS Stream, AlmaLinux, Rocky Linux and Oracle Linux hosts to RHEL. The variables replace putting the target flags into ``leapp_preupg_opts`` or ``leapp_upgrade_opts`` and are validated before the role changes the host.
- analysis, upgrade - when converting CentOS Stream, AlmaLinux, Rocky Linux or Oracle Linux to RHEL, set up Red Hat's public leapp repository and install the leapp packages from it when no other repository provides them, and set up the client tools repository and install ``subscription-manager`` from it only when the run registers the host with an activation key.

Breaking Changes / Porting Guide
--------------------------------

- analysis - registering the host during analysis, with CDN or Satellite activation keys, now requires ``leapp_analysis_allow_rhsm_changes: true``. Without it the role fails before it changes the host.
- analysis, upgrade - on RHEL 6, a failed registration with an activation key now stops the role. Previously the error was ignored and the run continued with the host possibly unregistered.
- analysis, upgrade - supplying only one of the organization and the activation key, or activation keys together with ``--no-rhsm`` or ``LEAPP_NO_RHSM=1``, now fails before the role changes the host. Previously the registration was skipped or the keys ignored.

v1.7.7
======

Minor Changes
-------------

- Add GPLv3 license header for sr_fingerprint module.
- Change structure of tmt plans, add new context dimension and parametrize tests to be able to run tests in downstream.

Bugfixes
--------

- Call 'zipl' after boot loader changes on s390x architecture.
- Fix ``/var/log/leapp/ansible_leapp_*`` logs to retain the full initialization record (job header, system facts, and non-RHEL packages)
- Fix latest-kernel remediation to select the newest installed kernel and remove older kernels using RPM version ordering.
- Install the required ``dracut-config-rescue`` package to ensure the rescue kernel is recreated correctly after the upgrade.

v1.7.6
======

Minor Changes
-------------

- Add .coderabbit.yaml configuration file with infra.leapp code conventions for automated PR reviews.
- Document code conventions and AI agent usage in CONTRIBUTING.md, explaining how to reference .coderabbit.yaml when using AI coding assistants.
- Introduce ``leapp_secure_logging`` variable to parametrize ``no_log`` on tasks handling sensitive data. Defaults to ``true``; set to ``false`` for debugging.

Bugfixes
--------

- Add ``no_log`` to subscription-manager register task to prevent activation key leakage in logs.
- Add ``| quote`` filter to variables interpolated in shell tasks to prevent shell injection.
- Fix corrupted grubenv remediation to perform backup and restore operations entirely on the managed node instead of the Ansible controller (CVE-2026-68562).
- Tighten permissions on PostgreSQL data backups created during remediation to prevent other users from reading sensitive database contents (CVE-2026-68563).

v1.7.5
======

Minor Changes
-------------

- Add a manual ``Generate changelog and open release PR`` workflow that runs ``antsibull-changelog release``, bumps ``galaxy.yml``, builds the collection, runs ``ansible-lint``, and opens a PR labeled ``release-on-merge`` with ``changelog`` and ``automated pr``.
- Add verbosity-based logging to reduce verbose output from slurp and set_fact tasks. Output is now suppressed by default but can be shown when running with -vvv or higher verbosity.
- Align GitHub Actions pins (e.g. ``actions/checkout@v6``, ``actions/setup-python@v6``) and use ``github.workspace`` instead of a disallowed ``GITHUB_``-prefixed repository variable for collection build paths.
- CI - add sanity test for ansible-core 2.16 with Python 3.12 to validate compatibility with the AAP 2.4 EE runtime.
- CI - run extra documentation linting on Python 3.12.
- Document maintainer release flow in ``RELEASE.md`` and link it from ``CONTRIBUTING.md``.
- Log role fingerprints in syslog.
- README - align structure and links for Red Hat Ansible Certified Content on Automation Hub (requirements, installation, support, and role paths).
- Refactor roles to ensure they gather their required facts
- Rework the ``Release`` workflow to run on merge of that PR, create the tag and GitHub release from the merge commit (so the tarball matches the updated ``CHANGELOG.rst``), then publish to Ansible Galaxy.
- Tests - rename play var ``diff`` to ``__diff`` in ``remediate_removed_kernel_drivers`` verify task.
- Update README with usage workflow, RHEL RPM install method, and rework example playbooks.
- Update report titles and keys to align with upstream leapp-repository changes, while preserving backward compatibility.
- Use Ansible certification checker version v2.0.0
- Use the ansible-collections/partner-certification-checker collection for CI.
- ansible-lint - skip only ``var-naming[no-role-prefix]`` instead of the entire ``var-naming`` rule.
- meta/runtime.yml - set ``requires_ansible`` to ``>=2.16.0`` with notes on managed-node compatibility.

v1.7.4
======

Major Changes
-------------

- However, in the case where the target system is not fully-updated - the analysis might pass, but the dnf update that the upgrade role does might bring some new inhibitors, hence the upgrade might fail.
- So, the proper approach would be to allow the analysis role do the required pre-upgrade steps so that the analysis is run on the same system as the upgrade.
- The analysis role historically runs only the pre-upgrade analysis that does not do any changes to the system.
- The analysis role now runs the pre-upgrade steps before running the analysis. This is done by setting the leapp_pre_upgrade_update variable to true.

Bugfixes
--------

- Calling dracut to rebuild initramfs to fix the issue.
- Remediation for RHEL 7 kernel modules does not work because modules remain after reboot in initramfs.

v1.7.3
======

Minor Changes
-------------

- Make the upgrade role inhibitor check message clearer that the analysis role has to be reexecuted until there are no inhibitors in the leapp report and that checking of inhibitors in the analysis role report can be skipped by using the leapp_check_analysis_results variable.

Bugfixes
--------

- Different archs have different extras repository name, the role should enable corresponding to arch repositories

v1.7.2
======

Minor Changes
-------------

- Copy leapp-preupgrade.log and leapp-upgrade.log from managed nodes to the controller node along with the reports to provide more information about the leapp execution.
- Fixed problem with upgrade execution due to undefined internal variable.
- The leapp_reports_controller_dir variable is now used correctly.

Bugfixes
--------

- Add `become false` to `delegate_to localhost` to avoid running these
- For example due to packages conflicts, due to incorrectly configured target repositories.
- However, this node runs the run_once task even as skipped.
- In the case when the first node in the inventory doesn't have leapp_remediation_todo defined, it is skipped.
- So this run_once task is never run on a not-skipped node and hence the dir is never created.
- Sometimes pre-upgrade and upgrade may fail even when there are no inhibitors.
- Tasks inside a block that has extra conditions must NOT have run_once true due to the following Ansible behavior.
- The roles should always copy logs to the controller to make it easier for the administrator to access the failures.
- These tasks do not require sudo permissions - they create subdirs and
- files in the work directory.
- tasks as sudo and hence prompting for root password.

v1.7.1
======

Major Changes
-------------

- Added leapp_copy_reports and leapp_create_remediation_hostvars variables to control the new analysis role behavior.
- Refactored log handling to use timestamped directories on the controller, controlled by the new leapp_workdir_controller variable.
- The analysis role now generates per-host remediation variables and a remediate.yml playbook. It reads pre-upgrade reports, matches found inhibitors to available remediations provided by the remediation role, and creates a host_vars directory containing variable files that set leapp_remediation_todo for each host.

Minor Changes
-------------

- 26.* does not throw this error.
- Add Fedora 43, remove Fedora 41.
- Add support for checkout@v6 action.
- Fix ansible-lint empty string compare error.
- Remove debug print from TFT workflow.
- Satellite registration is now optional. When ``satellite_organization`` and ``satellite_activation_key`` are not provided, registration is skipped, expecting the system to already be registered to the correct content view.
- Suppress inline-env-var error in leapp_relative_symlinks remediation.
- This is only needed because Automation Hub is using ansible-lint 24.12.2 for gating,
- contains an envvar=value specification.  Note that the current version of ansible-lint
- which throws an inline-env-var error here because it cannot tell if the context

v1.7.0
======

Minor Changes
-------------

- Add a remediation for the "Legacy network configuration found" inhibitor on the RHEL 9 to 10 upgrade path.
- Add a remediation for the "cgroups-v1 enabled on the system" inhibitor on the RHEL 9 to 10 upgrade path.
- Add a test for the cifs shares remediation.
- Add remediation role to move /usr directory to root partition when upgrading from RHEL 6 to 7.
- Add support for metalink field in custom repository definitions.
- Add test for unsupported kernel modules remediation.
- Add unit test for the leapp_old_postgresql_data remediation.
- Add warning about limited ongoing technical support for RHEL 6 upgrades.
- Do not output information about included custom repositories to avoid exposing URLs.
- Enable the remediate role for the RHEL 9 to 10 upgrade path.
- Ensure job_name is defined in all tests.
- Fix jinja warnings - use default variables for lists instead of jinja.
- Fix the post-upgrade on-demand update so that it will not execute if there are no post-upgrade repositories specified.
- Get default remediations by reading files from remediation tasks directory.
- Move common variables from analysis and upgrade into common.
- Move parse_leapp_report to common role instead of being a standalone role.
- Refactor code to remove some ansible-lint warnings and errors.
- Refactor kernel modules management into common manage_kernel_modules.yml task.
- Refactor remediations - extract common code into remediation main.yml - use conditionals/blocks instead of fail/rescue for flow control.
- Remove extra collection dependencies from readmes and collection-requirements.yml files.
- Remove leapp-upgrade package before each test to ensure role will install it.
- Remove leapp_inhibitors from vars file - it is a set_fact.
- Remove outdated (pre-upgrade) bootloader kernel entries.
- Remove roles/upgrade/meta/argument_spec.yml because it listed only a single outdated variable.
- Remove roles/upgrade/meta/collection-requirements.yml because meta/collection-requirements.yml should be on the collection root level only.
- Remove the dependency on the community.general.archive module.
- Remove the dependency on the community.general.rhsm_repository module.
- Remove the dependency on the community.general.yum_versionlock module.
- Rename leapp_infra_upgrade_system_roles_collection to a shorter and preciser leapp_system_roles_collection.
- Renamed Satellite activation key variables for clarity. ``leapp_satellite_activation_key_leapp`` is now ``leapp_satellite_activation_key``, ``leapp_satellite_activation_key_pre_leapp`` is now ``leapp_satellite_activation_key_post_analysis``, and ``leapp_satellite_activation_key_post_leapp`` is now ``leapp_satellite_activation_key_post_upgrade``. The old variables are now deprecated.
- Replace ansible.posix.mount module with the storage system role
- Replace ansible.posix.selinux module with the selinux system role
- Replace community.general.redhat_subscription module with the rhc system role.
- Set SR_ANSIBLE_INJECT_FACT_VARS to false by default in the CI.
- Updated remediate role to search for Leapp inhibitors by key first, with a fallback to title search. This improves search reliability when report titles are modified by Leapp.
- Variables for pre-upgrade and post-upgrade Satellite activation keys now default to the upgrade activation key, making them optional but recommended.
- Vendor community.general.modprobe module as infra.leapp.modprobe to remove dependency on community.general collection.
- refactor - handle INJECT_FACTS_AS_VARS=false by using ansible_facts instead
- sshd_remediation - remove when condition from sshd_remediation.yml which prevents the issue where the analysis role flags an inhibitor for sshd_config during a RHEL 8 to RHEL 9 upgrade but the remediation role skips it as it's not RHEL 7
- upgrade - Replaced the post_7_to_8_python_interpreter variable with leapp_post_upgrade_python_interpreter that affects Ansible interpreter used after a leapp upgrade to execute post-upgrade tasks. This change leaves the original variable functional, however, it is considered deprecated.

Deprecated Features
-------------------

- Rename variables of ALL roles in the collection to prefix them with __leapp_ to avoid conflicts with other roles. Older variables names are deprecated and will be removed in a future release.

Bugfixes
--------

- Add leapp_infra_upgrade_system_roles_collection to roles where it's applicable. Both to README and defaults/main.yml.
- Add parameter leapp_remediate_ssh_password_auth with default value true to remediate role.
- By default, this is true, which is the old default.
- Convert pipeline to list and use first to get first element for Ansible 2.9 support
- Ensure that unsupported kernel modules are unloaded before running leapp upgrade.
- Fix configuring local_repos_leapp yum repositories file. Previously, it was hardcoded to __leapp_repo_file regardless of whether file key was provided with one of local_repos_leapp
- Fixed Satellite registration handling.
- Fixed task responsible for removing package version locks that would fail if versionlock sub-command for dnf/yum was not available.
- Fixing CI workflow to rebuild collection for Automation Hub using redhat.rhel_system_roles collection as dependency.
- The default leapp_remediate_ssh_password_auth true might lock out your Ansible session and the play will
- The leapp_inhibitors variable is sometimes not defined
- The reboot module does use the `timeout` keyword.  Do not worry about 2.9 support.
- This parameter is used to determine whether to remediate SSH password authentication by setting PasswordAuthentication to no
- Use the split string method instead of the filter for 2.9 support.
- and PermitRootLogin to prohibit-password.
- fail if you are using Ansible with ssh and password authentication.
- fixed missing leapp package when upgrade role is run without running the analysis role first
- version locking dependencies for community.general to be less than 12"

v1.6.1
======

Minor Changes
-------------

- Introduce support for upgrading from RHEL 9 to 10.

Bugfixes
--------

- Adding required collections as dependencies to galaxy.yml file now that is working better
- Also adding all community.general modules to ansible-lint config to mock them so they do not error at import time

v1.6.0
======

Major Changes
-------------

- Add check for /boot/loader/entries for old RHEL version kernels to post upgrade to RHEL 8+ based upon current RHEL 8 to 9 upgrade documentation.
- Add removal of previous version RHEL packages as the default based upon current RHEL 8 to 9 upgrade documentation.
- Add update of rescue kernel if an old one is present based upon current RHEL 7 to 8 and 8 to 9 upgrade documentation.
- Implement post-upgrade release version set/unset for 'RHUI' upgrade type. By default, RHUI repositories are no longer version-locked after an upgrade and will be updated to the latest available content.

Minor Changes
-------------

- fixing readme's links so they work outside of github.

Bugfixes
--------

- fixed typo 'community.generalbuiltin.modprobe' to 'community.general.modprobe'

v1.5.1
======

Minor Changes
-------------

- Update release workflow to build changelog first

v1.5.0
======

Major Changes
-------------

- Added support for RHEL 7 -> 8 in the infra.leapp.remediate role
- Rewrote the remediate playbooks to use conditional logic and skip tasks that do not need to run

Minor Changes
-------------

- Added pam_tally2 remediation for RHEL 7
- Updated documentation in support of the extended remediate role
- Use community.general.modprobe in leapp_loaded_removed_kernel_drivers.yml remediation

v1.4.1
======

Minor Changes
-------------

- Add leapp_env_vars optional variable for defining leapp environment variables
- Add option to skip the initial update and reboot of the pre-upgraded server
- Add optional parameter for allowing caching of facts within AAP
- Consolidate analysis and upgrade custom-local-repos.yml task files to infra.leapp.common custom_local_repos.yml.
- Ensure leapp_upgrade_repositories.repo only has content from the current run of local_repos_leapp variable.
- Fix minor documentation typo for /etc/yum.repos.d
- Support optional gpgkey and repo_gpgcheck yum repository attributes
- Update example playbooks and variables from 8.8 to 8.10.
- Use infra.leapp.common custom_local_repos.yml to generate all repository files.

v1.4.0
======

Major Changes
-------------

- Change Leapp report schema from default (1.0.0) to new 1.2.0 for analysis and upgrade.

Minor Changes
-------------

- Added variables to the leapp_resume task to control task retries and delays.

Bugfixes
--------

- Run leapp with increased per-process file descriptor limit

v1.3.1
======

Minor Changes
-------------

- Allow treating all high severity findings as inhibitors
- Do not try to read analysis report when check_leapp_analysis_results is false.
- Fix check-inodes.sh script introduced error.
- Move fact capture from analysis to ensure that facts are representative of the system immediately before upgrade.

Bugfixes
--------

- Correct /var/log/leapp mode to 0700
- Fix regressions impacting upgrade role

v1.3.0
======

Major Changes
-------------

- Move collection dependencies from galaxy.yml to requirements.yml

Minor Changes
-------------

- Add infra_leapp_upgrade_system_roles_collection variable for specifying fedora.linux_system_roles or redhat.rhel_system_roles
- Allow listing known inhibitors for which remediations are available

v1.2.0
======

Major Changes
-------------

- Add capturing of high (error) findings in analysis and upgrade.
- Add remediation role to remediate the system based on available remediation playbooks.
- Add support for using custom repositories for Leapp upgrades (leapp_upgrade_type == "custom").
- Improve reporting of inhibitors and high (error) findings
- added a boolean to allow users to skip RHSM unlock after leapp upgrade
- added a boolean to allow users to skip the dnf update after the upgrade has completed
- added a string to allow users to lock RHSM to a specified release after leapp upgrade

Minor Changes
-------------

- Add option to unload kernel modules prior to running leapp upgrade (kernel_modules_to_unload_before_upgrade).
- Add variable check_leapp_analysis_results which if set to false (true by default) allows to not check previous leapp analysis json results for inhibitors.
- Add variable for setting ansible_python_interpretor for RHEL 7 to 8 upgrades post upgrade post_7_to_8_python_interpreter.
- Capture leapp_inhibitors via set_stats for job artifacts.
- Fix analysis handler for Satellite registration (add conditional for if pre_leapp key is defined).
- For RHEL 6 upgrades, similarly capture inhibitor and high errors for not enough space for display in output and inclusion into set_stats for leapp_inhibitors.
- Variabilize reboot_timeout and upgrade_timeout.

Bugfixes
--------

- Remove obsolete versions from CI workflow and add newer ones

v1.1.4
======

Bugfixes
--------

- switched template to jinja vars for version upgrade verification

v1.1.3
======

Minor Changes
-------------

- Add the default variables async_timeout_maximum and async_poll_interval which configure the timeout and polling values respectively for asynchronous task execution. - Setting async/poll values as default vars will allow override timer values based on the end user's particular needs.
- Set the default to "disabled" in the selinux_mode default variable - This resolves an issue with a missing Ansible fact for servers where selinux is disabled

Bugfixes
--------

- Fixed common role to resolve incorrect timestamps in log files
- Fixed os_path is undefined error in upgrade role

v1.1.2
======

Bugfixes
--------

- Fixed shell tasks to use the correct variable "os_path"

v1.1.1
======

Minor Changes
-------------

- Added os_path variable
