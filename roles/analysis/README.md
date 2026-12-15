# Analysis

The `analysis` role is used to create the Leapp pre-upgrade report on the target hosts. It also saves a copy of the current ansible facts under the `/etc/ansible/facts.d` directory for validation after upgrade.

The role is considered minimally invasive and hopefully will fly under the radar of your enterprise change management policy. That said, it does install the RHEL rpm packages that provide the Leapp framework if they are not already present. While application impact is very low, it may require a change ticket depending on how pedantic your policies are.

This role will not fail if there are inhibitors found, it will throw a warning. However, there is a fact available `upgrade_inhibited` which indicates whether the upgrade will be inhibited or not and you can choose to fail your own playbook using this variable.

## Generated remediations

Analysis role generates hostvars files for each node that runs pre-upgrade.
It reads pre-upgrade reports and matches found inhibitors to available remediations provided by the `remediation` role.

`analysis` role creates the directory `host_vars` in the `{{ leapp_workdir_controller }}` directory.
It generates variable files that set the `leapp_remediation_todo` variable with available remediations for existing inhibitors, based on each node's pre-upgrade report.

The role also generates a `remediate.yml` playbook that you can use to run remediation for all nodes.

## Role variables

| Name                      | Type   | Default value | Description |
|---------------------------|--------|---------------|-------------|
| leapp_upgrade_type        | String | "cdn"         | Set to "cdn" for hosts registered with Red Hat CDN, "rhui" for hosts using rhui repos, "satellite" for hosts registered to Satellite, and "custom" for custom repos. |
| leapp_analysis_allow_rhsm_changes | Boolean | false | Allow analysis to change the host's RHSM setup, such as registering it with activation keys or installing `subscription-manager`. Does not affect the `upgrade` role. |
| leapp_pre_upgrade_update  | bool   | false         | Whether to make the role clear the versionlock list, update all packages and optionally reboot if any packages were updated. This can be destructive and cause downtime. |
| leapp_reboot_timeout      | Int    | 7200          | Integer for maximum seconds to wait for reboot to complete. |
| leapp_post_reboot_delay   | Int    | 120           | Integer to pass to the reboot post_reboot_delay option. |

## Converting your distribution to RHEL

The Leapp allows conversion of other distributions to RHEL during the upgrade. The recognized distributions for conversion are CentOS Stream, AlmaLinux, Rocky Linux, and Oracle Linux, from an EL8 or newer source. In order to run analysis with the conversion enabled, set the `leapp_target_os` variable to `rhel`.

On non-RHEL sources, the role sets up Red Hat's public repositories when the packages they provide are neither installed nor available from another repository, and installs the leapp packages from the leapp repository. The client tools repository for `subscription-manager` is only set up, and the package installed from it, when analysis registers the host with an activation key, which requires `leapp_analysis_allow_rhsm_changes: true`.

While there is currently no official support for the conversion process in Leapp, there is a [Knowledgebase article](https://access.redhat.com/kb/7141841) for the Leapp utility that can help with the upgrade and conversion journey.

## RHSM registration

For the "cdn" and "satellite" upgrade types, Leapp uses Red Hat Subscription Management (RHSM), and the host is expected to be registered already. Optionally, the role can register it with an organization and activation key:

- Set both the organization and an activation key for the selected upgrade type, or neither. Setting only one fails before the role changes the host. A post-analysis activation key requires the full pair.
- Registering during analysis requires `leapp_analysis_allow_rhsm_changes: true`, which allows registration and installation of subscription-manager if not present.
- Activation keys cannot be combined with `--no-rhsm` in `leapp_preupg_opts` or `LEAPP_NO_RHSM=1` in `leapp_env_vars`.

With activation keys, the role installs `subscription-manager` if it is missing, then registers the host again, replacing its current registration. On RHEL 7 and later the registration uses the `rhc` system role, which also registers the host with Red Hat Insights; on RHEL 6 the role runs `subscription-manager register` directly instead. The registration uses the RHSM server configured on the host, so make sure it points to the intended service, Red Hat CDN or your Satellite.

When the `subscription-manager` is installed by this collection and you are using a Satellite content source, it needs to be pointed to your Satellite. On RHEL 7 and later, set the `rhc` role's own variables in your playbook or inventory, such as `rhc_server`, `rhc_baseurl` and `rhc_repo_ca_cert_src`. They are passed to the `rhc` role when this role registers the host. `rhc_state`, `rhc_organization` and `rhc_auth` are always set by this role from the organization and activation key variables. On RHEL 6 these variables have no effect: `subscription-manager register` uses the RHSM server configured on the host, so point the host at your Satellite before running the role. See the `rhc` role [documentation](https://github.com/linux-system-roles/rhc#role-variables) for the available variables.

## CDN variables

These variables are **optional**. Leave them empty to use the host's existing registration with Red Hat CDN. These take effect only when `leapp_upgrade_type` is set to `cdn`.

| Name                     | Type   | Default value | Description |
|--------------------------|--------|---------------|-------------|
| leapp_cdn_organization   | String | ""            | Organization ID to register with Red Hat CDN. |
| leapp_cdn_activation_key | String | ""            | Activation key to register with Red Hat CDN. |

## Satellite variables

Activation keys provide a method to identify content views available from Red Hat Satellite. To do in-place upgrades using Satellite, both the current RHEL version and the next RHEL version repositories must be available. These variables are **optional** — if `leapp_satellite_organization` and `leapp_satellite_activation_key` are left empty (the default), the satellite registration is skipped and the system is expected to already be registered to the correct content view for the upgrade. Registering during analysis requires `leapp_analysis_allow_rhsm_changes: true`, otherwise the role fails before it changes the host. If both variables are provided and analysis is allowed to change RHSM, the collection will register the system using the specified activation key. In case the system uses a different content view than the one used for the upgrade, one can specify the `leapp_satellite_activation_key_post_analysis` in order to register to it after the analysis concludes, leaving the system in its original state. If not specified, the system will remain registered to the `leapp_satellite_activation_key` used during the analysis. The post-analysis registration is also skipped if the organization or post-analysis activation key is empty.

| Name                                         | Type   | Default value                  | Description |
|----------------------------------------------|--------|--------------------------------|-------------|
| leapp_satellite_organization                 | String | ""                             | Organization used in Satellite definition. |
| leapp_satellite_activation_key               | String | ""                             | Activation key for the content view including both the current RHEL version and the next version. |
| leapp_satellite_activation_key_post_analysis | String | leapp_satellite_activation_key | Activation key for the current RHEL version content view to register to after analysis. |
| leapp_repos_enabled                          | List   | []                             | Satellite repo for the satellite client RPM install. |

## Custom repos variables

See comments in defaults/main.yml for additional details.

| Name                            | Type          | Default value | Description |
|---------------------------------|---------------|---------------|-------------|
| leapp_local_repos_pre           | List of dicts | []            | Used to configure repos before running leapp analysis / installing leapp packages. |
| leapp_local_repos               | List of dicts | []            | Used to configure next version repos in /etc/leapp/files/leapp_upgrade_repositories.repo. |
| leapp_local_repos_post_analysis | List of dicts | []            | Used to return repos to previous state after leapp analysis if necessary. |

## Optional variables

| Name                                        | Type              | Default value               | Description |
|---------------------------------------------|-------------------|-----------------------------|-------------|
| leapp_answerfile                            | Multi-line String | ""                          | If defined, this is written to `/var/log/leapp/answerfile` before generating the pre-upgrade report. |
| leapp_preupg_opts                           | String            | ""                          | Optional string to define command line options to be passed to the `leapp` command when running the pre-upgrade. |
| leapp_target_os                             | String            | ""                          | Leapp `--target-os` id of the upgrade and conversion target (e.g. rhel). Empty means the source distro. |
| leapp_target_version                        | String            | ""                          | Leapp `--target` version, e.g. `"10.3"`. |
| leapp_high_sev_as_inhibitors                | Boolean           | false                       | Treat all high severity findings as inhibitors. |
| leapp_known_inhibitors                      | List              | []                          | List of keys of known inhibitors ignored when setting upgrade_inhibited and leapp_inhibitors. |
| leapp_env_vars                              | Dict              | {}                          | Environment variables to use when running `leapp` command. See defaults/main.yml for example. |
| leapp_os_path                               | String            | $PATH                       | Option string to override the $PATH variable used on the target node. |
| leapp_async_timeout_maximum                 | Int               | 7200                        | Variable used to set the asynchronous task timeout value (in seconds). |
| leapp_async_poll_interval                   | Int               | 60                          | Variable used to set the asynchronous task polling internal value (in seconds). |
| leapp_bypass_fs_checks                      | Boolean           | false                       | Set to `true` to bypass filesystem capacity checks. |
| leapp_system_roles_collection               | String            | "fedora.linux_system_roles" | Set which Ansible Collection to use for System Roles. For community/upstream, use 'fedora.linux_system_roles'. For the RHEL, AAP, use 'redhat.rhel_system_roles'. |
| leapp_workdir_controller                    | String            | {{ playbook_dir }}          | Directory on the control node to store reports from managed-nodes generated by this role and by leapp, hostvars with pre-defined remediations, and remediation.yml playbook. |
| leapp_copy_reports                          | Boolean           | true                        | Copy leapp report files (JSON and text) from managed nodes to the controller. Reports are stored in the directory defined by the `leapp_workdir_controller` variable in a timestamped directory |
| leapp_create_remediation_hostvars           | Boolean           | true                        | Create host_vars files and a remediation playbook on the controller in a directory defined by the `leapp_workdir_controller` variable. Each host gets its own host_vars file with `leapp_remediation_todo` variable. A `remediate.yml` playbook is created that uses these host variables. |
| leapp_secure_logging                        | Boolean           | true                        | When `true`, tasks that handle sensitive data (such as Satellite credentials) have logging suppressed. Set to `false` to allow logging of these tasks for debugging. |

## Example playbook

See [`analysis.yml`](https://github.com/redhat-cop/infra.leapp/tree/main/playbooks/analysis.yml)

## Authors

Bob Mader, Mike Savage, Jeffrey Cutter, David Danielsson, Scott Vick

## License

MIT
