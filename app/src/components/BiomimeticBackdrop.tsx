import React from 'react';
import {StyleSheet, View} from 'react-native';
import {bioColors} from '../theme/biomimetic';

export function BiomimeticBackdrop() {
  return (
    <View
      pointerEvents="none"
      accessible={false}
      style={StyleSheet.absoluteFill}>
      <View style={styles.deepTop} />
      <View style={styles.deepBottom} />
    </View>
  );
}

export function OrganicIconOrb({size = 36}: {size?: number}) {
  return (
    <View
      pointerEvents="none"
      accessible={false}
      style={[
        styles.iconOrb,
        {
          width: size,
          height: size,
          borderTopLeftRadius: size * 0.6,
          borderTopRightRadius: size * 0.4,
          borderBottomRightRadius: size * 0.65,
          borderBottomLeftRadius: size * 0.35,
        },
      ]}
    />
  );
}

const styles = StyleSheet.create({
  deepTop: {
    flex: 1,
    backgroundColor: bioColors.deep,
  },
  deepBottom: {
    flex: 1,
    backgroundColor: bioColors.deep2,
  },
  iconOrb: {
    backgroundColor: 'rgba(0, 255, 160, 0.25)',
    borderWidth: 1.5,
    borderColor: bioColors.cyan,
  },
});
