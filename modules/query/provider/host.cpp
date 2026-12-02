#include <scpp/exception.hpp>
#include <functional>
#include <iostream>

namespace App {
	std::function<scpp::string(scpp::string)> open_query_provider_();
}

int main()
{
	try {
		auto respond = App::open_query_provider_();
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
