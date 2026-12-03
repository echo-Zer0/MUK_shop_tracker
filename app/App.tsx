import React from 'react';
import {StatusBar} from 'react-native';
import {SafeAreaProvider} from 'react-native-safe-area-context';
import {AppNavigator} from './src/navigation/AppNavigator';
import {bioColors} from './src/theme/biomimetic';

export default function App() {
  return (
    <SafeAreaProvider>
      <StatusBar barStyle="light-content" backgroundColor={bioColors.deep} />
      <AppNavigator />
    </SafeAreaProvider>
  );
}
