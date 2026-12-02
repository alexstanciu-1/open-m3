#include <scpp/exception.hpp>
#include <functional>
#include <iostream>

namespace App {
	std::function<scpp::string(scpp::string)> open_query_provider_(scpp::bool_t);
}

// Bind this provider binary to the capabilities of its build toolchain.
#if __has_include(<scpp/mysqli/stmt_read_one_int_string.hpp>)
constexpr bool typed_pair = true;
#else
constexpr bool typed_pair = false;
#endif

int main()
{
	try {
		auto respond = App::open_query_provider_(typed_pair);
		std::string line;
		while (std::getline(std::cin, line)) {
			auto reply = respond(scpp::string(line.data(), line.size()));
			std::cout.write(reply.data(), reply.size()) << std::endl;
		}
	}
	catch (const scpp::exception &error) {
		auto message = error.get_message();
		std::cerr.write(message.data(), message.size()) << '\n';
		return 1;
	}
}
