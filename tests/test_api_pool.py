import io
import unittest

from unittest import mock

from routeros_api import RouterOsApiPool
from routeros_api import api
from routeros_api import api_socket
from routeros_api import base_api
from routeros_api import exceptions


class TestRouterOsApiPoolContextManager(unittest.TestCase):
    @staticmethod
    def make_socket(*sentences):
        response = b''.join(
            base_api.encode_length(len(word)) + word
            for sentence in sentences
            for word in sentence + [b'']
        )
        socket = mock.Mock()
        socket.receive.side_effect = io.BytesIO(response).read
        return socket

    @mock.patch('routeros_api.api_socket.get_socket')
    def test_context_returns_api_and_disconnects(self, get_socket):
        socket = self.make_socket(
            [b'!done', b'.tag=1'],
            [b'!re', b'=name=ether1', b'.tag=2'],
            [b'!done', b'.tag=2'],
        )
        get_socket.return_value = socket
        pool = RouterOsApiPool('router', plaintext_login=True)

        with pool as router_api:
            self.assertIsInstance(router_api, api.RouterOsApi)
            self.assertIs(router_api, pool.get_api())
            self.assertTrue(pool.connected)
            self.assertEqual(router_api.get_resource('/interface').get(), [{'name': 'ether1'}])
            socket.close.assert_not_called()

        get_socket.assert_called_once()
        socket.close.assert_called_once_with()
        self.assertFalse(pool.connected)
        self.assertIsInstance(pool.socket, api_socket.DummySocket)

    @mock.patch('routeros_api.api_socket.get_socket')
    def test_context_does_not_suppress_exception(self, get_socket):
        socket = self.make_socket([b'!done', b'.tag=1'])
        get_socket.return_value = socket
        pool = RouterOsApiPool('router', plaintext_login=True)
        error = RuntimeError('operation failed')

        with self.assertRaises(RuntimeError) as caught:
            with pool:
                raise error

        self.assertIs(caught.exception, error)
        socket.close.assert_called_once_with()
        self.assertFalse(pool.connected)

    @mock.patch('routeros_api.api_socket.get_socket')
    def test_failed_login_disconnects(self, get_socket):
        socket = self.make_socket(
            [b'!trap', b'=message=login failed', b'.tag=1'],
            [b'!done', b'.tag=1'],
        )
        get_socket.return_value = socket
        pool = RouterOsApiPool('router', plaintext_login=True)

        with self.assertRaises(exceptions.RouterOsApiCommunicationError):
            with pool:
                self.fail('The context body ran despite failed login')

        socket.close.assert_called_once_with()
        self.assertFalse(pool.connected)
        self.assertIsInstance(pool.socket, api_socket.DummySocket)

    @mock.patch('routeros_api.api_socket.get_socket')
    def test_failed_socket_creation_preserves_exception(self, get_socket):
        error = exceptions.RouterOsApiConnectionError('connection failed')
        get_socket.side_effect = error
        pool = RouterOsApiPool('router', plaintext_login=True)

        with self.assertRaises(exceptions.RouterOsApiConnectionError) as caught:
            with pool:
                self.fail('The context body ran despite failed connection')

        self.assertIs(caught.exception, error)
        self.assertFalse(pool.connected)
        self.assertIsInstance(pool.socket, api_socket.DummySocket)

    @mock.patch('routeros_api.api_socket.get_socket')
    def test_pool_can_be_reused_after_exit(self, get_socket):
        first = self.make_socket([b'!done', b'.tag=1'])
        second = self.make_socket([b'!done', b'.tag=1'])
        get_socket.side_effect = [first, second]
        pool = RouterOsApiPool('router', plaintext_login=True)

        with pool as first_api:
            self.assertTrue(pool.connected)
        with pool as second_api:
            self.assertTrue(pool.connected)

        self.assertIsNot(first_api, second_api)
        self.assertEqual(get_socket.call_count, 2)
        first.close.assert_called_once_with()
        second.close.assert_called_once_with()
        self.assertFalse(pool.connected)
