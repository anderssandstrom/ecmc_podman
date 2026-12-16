#!/bin/bash
set -euo pipefail
cd "$1"
version=$2
ecmc_version=$3
epics_version=$4
sed -i 's/^ARCH_FILTER[[:space:]]*=.*/ARCH_FILTER = linux-%/' GNUmakefile
# Use the container's exact ECMC and EtherLab installations.
printf '\nREQUIRED += ecmc\nREQUIRED += asyn\nREQUIRED += ruckig\nruckig_VERSION = PSI_default\necmc_VERSION = %s\nasyn_VERSION = PSI_default\nUSR_CXXFLAGS += -I/opt/etherlab/include\nUSR_LDFLAGS += -L/opt/etherlab/lib -Wl,-rpath=/opt/etherlab/lib\n' "$ecmc_version" >> GNUmakefile
make build EPICS_VERSIONS="$epics_version" LIBVERSION="$version" ecmc_VERSION="$ecmc_version"
make install EPICS_VERSIONS="$epics_version" LIBVERSION="$version" ecmc_VERSION="$ecmc_version"
module=$(basename "$PWD")
test -f "/ioc/modules/$module/$version/R$epics_version/lib/$EPICS_HOST_ARCH/lib$module.so"
