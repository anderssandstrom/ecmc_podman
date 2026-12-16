# ECMC Podman simulation runtime

Build and run EPICS/ECMC IOCs in a Linux container on Linux or macOS.
Used by [ECMC Engineering Studio](https://github.com/anderssandstrom/ecmc_engineering)
for virtual commissioning and automated regression tests.

The image contains EPICS Base 7.0.10, PSI require/misc, asyn, motorECMC,
Ruckig, EtherLab userspace, ECMC, ECMCCFG, ECMCCOMP and Python hardware models.
Host configuration files are mounted read-only; no host EPICS installation is
required to run the IOC.

## Quick start

Install Podman. On macOS, initialize its Linux VM once and start it:

```bash
podman machine init
podman machine start
```

Allow several GB of disk space and approximately 8 GB of VM memory for builds.

```bash
./build-image.sh
./run-sim.sh --ioc-name SIMIOC examples/smoke/startup.cmd
```

Type `exit` at the IOC prompt to stop. The container is removed automatically.
The default image tag is `ecmc-dev:v11.2.0_RC1`; it is a pinned baseline,
not the latest ECMC release.

## Run your configuration

```bash
./run-sim.sh --ioc-name SIMIOC --hardware-sim /path/to/startup.cmd
```

By default, the launcher prepares a temporary startup using installed module
versions and simulated EtherCAT (`SIM=1`). Use `--as-is` to disable rewriting,
`--root` for shared configuration trees, and `--dry-run` to inspect commands.
The optional hardware models provide functional feedback, not deterministic
real-time or electrical simulation.

Connect host EPICS clients using:

```bash
export EPICS_CA_AUTO_ADDR_LIST=NO
export EPICS_CA_ADDR_LIST=127.0.0.1
```

Channel Access port 5064 is published locally; only one IOC can bind it at a
time. Use `--no-ports` when host access is unnecessary.

## Local development and Engineering Studio

From the engineering repository root:

```bash
./start_engineering_qt.sh
```

Use **Simulate** in Studio, or build/run directly with local sibling checkouts:

```bash
./ecmc_podman/run-sim.sh --local-sources --image ecmc-dev:local \
  --ioc-name SIMIOC /path/to/startup.cmd
```

Local builds require host Git and Python 3. They include local source edits,
detect source changes and reuse matching images or cached build layers.
The original checkouts are not changed.

Optional Safety, DAQ, FFT and GRBL builds are documented on the
[plugin integration branch](https://github.com/anderssandstrom/ecmc_podman/tree/feature/plugin-integration-tests),
which Engineering Studio currently uses for plugin testing.

## Custom builds and documentation

Use `--ecmc-ref`, `--ecmccfg-ref` and `--ecmccomp-ref` to select remote
sources; corresponding `--MODULE-version` options select installed module
names. Keep module versions compatible. Native ARM64 and x86-64 builds are
supported.

- [Detailed runtime guide](RUNTIME_GUIDE.md): build options, source caching,
  startup preparation, hardware model settings, networking and troubleshooting.
- `./build-image.sh --help` and `./run-sim.sh --help` for CLI options.

Offline checks:

```bash
bash -n build-image.sh run-sim.sh container/*.sh
python3 -m unittest discover -s tests -v
```
