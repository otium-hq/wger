# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# Django
from django.test import override_settings
from django.urls import reverse

# wger
from wger.core.tests.base_testcase import WgerTestCase


class OwnHomeTestCase(WgerTestCase):
    """
    WGER_OWN_HOME leaves out what only makes sense on a public site
    """

    def links(self):
        """The addresses of the links that are on the login page and on a page behind it"""
        pages = [self.client.get(reverse('core:user:login')).content.decode()]
        self.user_login('test')
        pages.append(self.client.get(reverse('software:api')).content.decode())
        return [
            [
                link
                for link in (
                    'play.google.com',
                    reverse('core:imprint'),
                    reverse('software:tos'),
                    reverse('core:user:password_reset'),
                    reverse('nutrition:bmi:view'),
                    reverse('nutrition:calories:view'),
                    'class="dropdown-item" href="' + reverse('core:language:browser_language'),
                )
                if link in page
            ]
            for page in pages
        ]

    @override_settings(WGER_SOURCE_URL='https://code.example.com/our-wger')
    def test_a_changed_wger_links_to_its_own_code(self):
        response = self.client.get(reverse('core:user:login'))

        self.assertContains(response, 'href="https://code.example.com/our-wger"')

    def test_a_public_site_has_them_all(self):
        login, inside = self.links()

        self.assertEqual(len(login), 7)
        self.assertEqual(len(inside), 6)  # signed in, nobody asks for a new password

    @override_settings(WGER_OWN_HOME=True)
    def test_a_home_only_keeps_the_choice_of_language(self):
        language = 'class="dropdown-item" href="' + reverse('core:language:browser_language')

        self.assertEqual(self.links(), [[language], [language]])
