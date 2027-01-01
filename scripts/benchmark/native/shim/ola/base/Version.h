// OLA's configure script writes this from a template. Its command line flags print it.
#pragma once

#include <string>

namespace ola {
namespace base {

class Version {
 public:
  static std::string GetVersion() { return "0"; }
  static std::string GetBuildName() { return "benchmark"; }
};

}  // namespace base
}  // namespace ola
